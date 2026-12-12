"""Local reproduction controls, durable checkpoints, and request replay."""

import hashlib
import io
import json
import select
import signal
import sys
import threading
import time
from datetime import date, timedelta
from email.message import Message
from pathlib import Path
from urllib.request import urlopen
from urllib.response import addinfourl

_active = None


def atomic_write(path, content):
    """Publish a complete file; interrupted writes never replace a checkpoint."""
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_bytes(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


class ReproductionRuntime:
    """Own one resumable local run; control commands never change cloud jobs."""

    def __init__(self, root, stream=None):
        self.folder = Path(root) / "data" / "processed" / "reproduction"
        self.path = self.folder / "state.json"
        self.stream = stream if stream is not None else sys.stdin
        self.ready = threading.Event()
        self.ready.set()
        self.closed = threading.Event()
        self.cancelled = threading.Event()
        self.lock = threading.RLock()
        self.stage = ("Starting", 0, 1)
        self.requests = 0
        self.replayed = 0
        self.reader = None
        self.state = None

    def __enter__(self):
        import fcntl

        global _active
        if _active is not None:
            raise RuntimeError("Another local reproduction is already active.")
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock_file = (self.folder / "run.lock").open("a")
        try:
            fcntl.flock(self.lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            if self.path.exists():
                self.state = json.loads(self.path.read_text(encoding="utf-8"))
                if self.state.get("version") != 1:
                    raise ValueError("Unsupported reproduction checkpoint version.")
                if self.state.get("complete"):
                    self.clear_completed()
            if self.state is None:
                last = date.today().replace(day=1) - timedelta(days=1)
                self.state = {
                    "version": 1, "start_month": "2021-01",
                    "end_month": last.strftime("%Y-%m"),
                    "run_ids": {}, "loaded_rows": {}, "complete": False,
                }
                self.save()
            else:
                print(f"Resuming saved run through {self.state['end_month']}.", flush=True)
            self.replaying = bool(list(self.folder.glob("response-*.json")))
            _active = self
            self.previous_sigint = signal.getsignal(signal.SIGINT)
            signal.signal(signal.SIGINT, self.interrupt)
            if self.stream.isatty():
                print("Commands: pause + Enter; resume + Enter. Ctrl+C stops safely; "
                      "run python reproduce.py again to resume.", flush=True)
                self.reader = threading.Thread(target=self.read_commands, daemon=True)
                self.reader.start()
            return self
        except BaseException:
            _active = None
            self.lock_file.close()
            raise

    def __exit__(self, error_type, error, traceback):
        global _active
        self.closed.set()
        self.cancelled.set()
        self.ready.set()
        if self.reader is not None:
            self.reader.join(timeout=1)
        signal.signal(signal.SIGINT, self.previous_sigint)
        _active = None
        self.lock_file.close()
        if error_type is not None:
            print("Run stopped. Resume with: python reproduce.py", flush=True)

    def interrupt(self, signum, frame):
        """Release paused workers and stop queued requests before unwinding."""
        self.cancelled.set()
        self.ready.set()
        raise KeyboardInterrupt

    def save(self):
        with self.lock:
            atomic_write(self.path, json.dumps(self.state).encode("utf-8"))

    def command(self, value):
        """Request a pause or release it; actual pauses occur at safe boundaries."""
        if value.strip().lower() == "pause":
            self.ready.clear()
            print("Pause requested; finishing the active request or database batch.", flush=True)
        elif value.strip().lower() == "resume":
            self.ready.set()
            print("Continuing.", flush=True)
        elif value.strip():
            print("Use pause or resume, followed by Enter.", flush=True)

    def read_commands(self):
        while not self.closed.is_set():
            readable, _, _ = select.select([self.stream], [], [], 0.2)
            if readable:
                line = self.stream.readline()
                if not line:
                    return
                self.command(line)

    def checkpoint(self):
        if self.cancelled.is_set():
            raise KeyboardInterrupt
        if not self.ready.is_set():
            print("Paused. Enter resume to continue; Ctrl+C to exit and resume later.", flush=True)
        while not self.ready.wait(0.2):
            if self.cancelled.is_set():
                raise KeyboardInterrupt
        if self.cancelled.is_set():
            raise KeyboardInterrupt

    def progress(self, label, done, total):
        """Display completed units, not estimated time or uncommitted database rows."""
        self.stage = (label, done, total)
        self.render()

    def render(self):
        with self.lock:
            label, done, total = self.stage
            ratio = done / total if total else 1
            filled = min(20, int(ratio * 20))
            bar = "#" * filled + "-" * (20 - filled)
            print(f"[{bar}] {ratio:6.1%} {done}/{total} {label} "
                  f"| HTTP {self.requests}, restored {self.replayed}", flush=True)

    def collected(self, module, run_id):
        self.state["run_ids"][module] = run_id
        self.save()
        self.clear_responses()

    def mark_prepared(self, path):
        self.state["prepared"] = str(Path(path).resolve())
        self.state["prepared_sha256"] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        self.save()
        self.clear_responses()

    def prepared_path(self):
        if "prepared" not in self.state:
            return None
        path = Path(self.state["prepared"])
        if (not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()
                != self.state["prepared_sha256"]):
            raise ValueError("Saved prepared data are missing or changed; cannot safely resume.")
        return path

    def bind_database(self, url):
        """Reject a changed destination once any database batches were committed."""
        identity = json.dumps([url.drivername, url.host, url.port, url.database])
        fingerprint = hashlib.sha256(identity.encode()).hexdigest()
        previous = self.state.get("database")
        if (previous is not None and previous != fingerprint
                and any(self.state["loaded_rows"].values())):
            raise ValueError("Database destination changed after loading began; "
                             "restore the original configuration to resume.")
        if previous != fingerprint:
            self.state["database"] = fingerprint
            self.save()

    def loaded(self, table, count):
        self.state["loaded_rows"][table] = count
        self.save()

    def complete(self):
        self.state["complete"] = True
        self.save()
        self.clear_completed()
        self.progress("Reproduction complete", 1, 1)

    def clear_responses(self):
        """Only the unfinished step needs an extra HTTP replay cache."""
        for path in self.folder.glob("response-*.*"):
            path.unlink()
        self.replaying = False

    def clear_completed(self):
        """Remove only files owned by a successfully completed run."""
        if self.state and self.state.get("prepared"):
            Path(self.state["prepared"]).unlink(missing_ok=True)
        self.clear_responses()
        self.path.unlink(missing_ok=True)
        self.state = None

    def open_url(self, request, *args, **kwargs):
        """Replay complete per-run responses; cache files contain no request URL or key."""
        self.checkpoint()
        url = request if isinstance(request, str) else request.full_url
        data = getattr(request, "data", None) or b""
        method = request.get_method() if hasattr(request, "get_method") else "GET"
        key = hashlib.sha256(method.encode() + b"\0" + url.encode() + b"\0" + data).hexdigest()
        body_path = self.folder / f"response-{key}.body"
        meta_path = self.folder / f"response-{key}.json"
        with self.lock:
            if meta_path.exists():
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                body = body_path.read_bytes()
                if hashlib.sha256(body).hexdigest() != meta["sha256"]:
                    raise ValueError("Saved response is corrupt; cannot safely replay it.")
                self.replayed += 1
                self.render()
                return self.response(body, meta, url)
        self.replaying = False
        with urlopen(request, *args, **kwargs) as response:
            body = response.read()
            meta = {
                "status": response.status,
                "headers": [(name, response.headers[name]) for name in
                            ("Content-Type", "Content-Encoding", "Last-Modified", "Date")
                            if response.headers.get(name)],
                "sha256": hashlib.sha256(body).hexdigest(),
            }
        with self.lock:
            atomic_write(body_path, body)
            atomic_write(meta_path, json.dumps(meta).encode("utf-8"))
            self.requests += 1
            self.render()
        self.checkpoint()
        return self.response(body, meta, url)

    @staticmethod
    def response(body, meta, url):
        headers = Message()
        for name, value in meta["headers"]:
            headers[name] = value
        return addinfourl(io.BytesIO(body), headers, url, meta["status"])


def checkpoint():
    if _active is not None:
        _active.checkpoint()


def progress(label, done, total):
    if _active is not None:
        _active.progress(label, done, total)


def open_url(request, *args, **kwargs):
    """Use ordinary urllib behavior unless local reproduction explicitly enables controls."""
    if _active is None:
        return urlopen(request, *args, **kwargs)
    return _active.open_url(request, *args, **kwargs)


def wait(seconds):
    """Keep rate limits for live requests; skip delays while replaying saved responses."""
    if _active is None:
        time.sleep(seconds)
        return
    checkpoint()
    if _active.replaying:
        return
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        checkpoint()
        time.sleep(min(0.2, max(0, deadline - time.monotonic())))
