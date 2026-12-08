"""Shared configuration for UN Comtrade collectors."""

import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def get_comtrade_key():
    """Return the key from the environment or root .env; raise if it is blank."""
    load_dotenv(PROJECT_ROOT / ".env")
    key = os.getenv("COMTRADE_API_KEY", "").strip()
    if not key:
        raise ValueError(
            "Set COMTRADE_API_KEY in the project .env or environment before downloading."
        )
    return key
