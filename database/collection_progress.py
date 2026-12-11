"""Persist successful collection coverage independently of published prices."""

from sqlalchemy import text

HISTORY_RECHECK_DAYS = 30

CREATE_PROGRESS_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS energy.collection_progress (
    pipeline TEXT PRIMARY KEY,
    checked_through DATE NOT NULL CHECK (EXTRACT(DAY FROM checked_through) = 1),
    checked_at TIMESTAMPTZ NOT NULL,
    next_history_check DATE NOT NULL
);
"""


def read_collection_progress(connection):
    """Read durable checkpoints shared by ephemeral scheduled runners."""
    return {
        row["pipeline"]: dict(row)
        for row in connection.execute(
            text("SELECT * FROM energy.collection_progress")
        ).mappings()
    }


def save_collection_progress(connection, records):
    """Commit checkpoints with their prices; never move coverage backwards."""
    if records:
        connection.execute(text("""
            INSERT INTO energy.collection_progress AS current_progress
                (pipeline, checked_through, checked_at, next_history_check)
            VALUES (:pipeline, :checked_through, :checked_at, :next_history_check)
            ON CONFLICT (pipeline) DO UPDATE SET
                checked_through = EXCLUDED.checked_through,
                checked_at = EXCLUDED.checked_at,
                next_history_check = EXCLUDED.next_history_check
            WHERE EXCLUDED.checked_through >= current_progress.checked_through
              AND EXCLUDED.checked_at >= current_progress.checked_at
        """), records)
