import shutil
import sqlite3
from pathlib import Path
from . import config

RECEIPT_SCHEMA = """
CREATE TABLE IF NOT EXISTS assistant_action_receipts (
  action_id TEXT PRIMARY KEY,
  thread_id TEXT NOT NULL,
  decision TEXT NOT NULL CHECK(decision IN ('approve','reject')),
  booking_id INTEGER,
  result_json TEXT NOT NULL,
  created_ts INTEGER NOT NULL
)
"""

def operational_db() -> Path:
    config.RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    target = config.RUNTIME_DIR / "psa.sqlite"
    if not target.exists():
        if not config.SOURCE_DB.exists():
            raise FileNotFoundError(f"Source database not found: {config.SOURCE_DB}")
        shutil.copy2(config.SOURCE_DB, target)
    with sqlite3.connect(target) as connection:
        connection.execute(RECEIPT_SCHEMA)
    return target

def connect(readonly: bool = True) -> sqlite3.Connection:
    path = operational_db()
    if readonly:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    else:
        connection = sqlite3.connect(path, timeout=15, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    return connection

def dict_rows(cursor: sqlite3.Cursor) -> list[dict]:
    return [dict(row) for row in cursor.fetchall()]

