"""SQLite WAL database initialization and connection lifecycle."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


# Bump when parsers/embedding views change so stale cached ASTs and embeddings are discarded.
# v5: Turkish OCR engine switch + FigureNode schema + FTS5 index (one-time re-parse of the
# whole documents_cache on first launch after updating).
CACHE_VERSION = 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents_cache (
    sha256 TEXT PRIMARY KEY,
    file_path TEXT NOT NULL,
    ast_json TEXT NOT NULL,
    embedding BLOB,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS idx_documents_cache_path ON documents_cache(file_path);
CREATE TABLE IF NOT EXISTS batches (
    batch_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    root_folder TEXT NOT NULL,
    operation_type TEXT NOT NULL,
    status TEXT NOT NULL,
    summary_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS file_operations (
    op_id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id TEXT NOT NULL REFERENCES batches(batch_id) ON DELETE CASCADE,
    original_path TEXT NOT NULL,
    new_path TEXT NOT NULL,
    op_type TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'planned'
);
CREATE INDEX IF NOT EXISTS idx_file_operations_batch ON file_operations(batch_id, op_id);
"""

# Full-text index over the cached AST corpus. unicode61 remove_diacritics=1 keeps
# Turkish letter folding deterministic (İ slides to i; ı/ş/ğ/ç/ö/ü stay letters).
FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(
    sha256 UNINDEXED,
    title,
    body,
    tokenize = 'unicode61 remove_diacritics 1'
);
"""


def fts5_available() -> bool:
    """FTS5 ships with CPython's bundled SQLite but may be missing on odd builds."""
    try:
        connection = sqlite3.connect(":memory:")
        try:
            connection.execute("CREATE VIRTUAL TABLE probe USING fts5(x)")
            return True
        finally:
            connection.close()
    except sqlite3.Error:
        return False


# Public capability flag (repository and the Kitaplık endpoints read it).
FTS5_AVAILABLE = fts5_available()
_FTS5 = FTS5_AVAILABLE


class Database:
    """Creates short-lived SQLite connections suitable for worker threads."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30, isolation_level="DEFERRED")
        try:
            connection.executescript(SCHEMA)
            if _FTS5:
                connection.executescript(FTS_SCHEMA)
            connection.execute("PRAGMA journal_mode=WAL")  # must run outside a transaction
            stored_version = connection.execute("PRAGMA user_version").fetchone()[0]
            if stored_version < CACHE_VERSION:
                connection.execute("DELETE FROM documents_cache")
                if _FTS5:
                    # The virtual table is a pure projection of documents_cache.
                    connection.execute("DELETE FROM documents_fts")
                connection.commit()
                connection.execute(f"PRAGMA user_version = {int(CACHE_VERSION)}")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=30, isolation_level="DEFERRED")
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=30000")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()
