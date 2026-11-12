"""Typed persistence operations for cache and filesystem transaction records."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any

from loguru import logger

from app.database.db import Database, FTS_SCHEMA, _FTS5

# Turkish case folding shared by the FTS index and queries: İ→i, I→ı and the
# combining dot above is stripped so every side sees the same letters.
_WS_RE = re.compile(r"\s+")
_FTS_TOKEN_RE = re.compile(r'"')


def _fts_fold(value: str) -> str:
    return (
        value.replace("\u0307", "")
        .replace("İ", "i")
        .replace("I", "ı")
        .lower()
    )


def _fts_match_query(query: str) -> str:
    tokens = [token for token in _WS_RE.split(query.strip()) if token]
    if not tokens:
        return ""
    quoted = [_FTS_TOKEN_RE.sub('""', token) for token in tokens]
    prefixed = [f'"{token}"* ' if len(token) >= 4 else f'"{token}"' for token in quoted]
    return " OR ".join(part.strip() for part in prefixed)


def _ast_fts_fields(ast_json: Any, file_path: str) -> tuple[str, str]:
    """Folded (title, body) from a cached AST dict; corrupt payloads degrade safely."""
    if not isinstance(ast_json, dict):
        return _fts_fold(file_path.rsplit("\\", 1)[-1]), ""
    title = str(ast_json.get("title") or "")
    parts: list[str] = []
    for heading in ast_json.get("headings") or []:
        if isinstance(heading, dict) and heading.get("text"):
            parts.append(str(heading["text"]))
    for section in ast_json.get("sections") or []:
        if not isinstance(section, dict):
            continue
        parts.extend(str(item) for item in section.get("paragraphs") or [])
        parts.extend(str(item) for item in section.get("code_blocks") or [])
        parts.extend(str(item) for item in section.get("equations") or [])
        for table in section.get("tables") or []:
            for row in table or []:
                parts.extend(str(cell) for cell in row or [])
    return _fts_fold(title), _fts_fold("\n".join(parts))


class Repository:
    """Small repository using explicit transactions for each operation."""

    def __init__(self, database: Database) -> None:
        self.database = database

    def get_cached_document(self, sha256: str) -> dict[str, Any] | None:
        with self.database.connect() as connection:
            row = connection.execute(
                "SELECT file_path, ast_json, embedding, updated_at FROM documents_cache WHERE sha256 = ?",
                (sha256,),
            ).fetchone()
        if row is None:
            return None
        try:
            ast_json = json.loads(row["ast_json"])
        except (json.JSONDecodeError, TypeError) as exc:
            # Corrupt cache rows must behave as a cache miss so the document gets
            # re-parsed and the broken record is overwritten, not skipped forever.
            logger.warning("Discarding corrupt cached AST for {}: {}", row["file_path"], exc)
            return None
        return {
            "file_path": row["file_path"],
            "ast_json": ast_json,
            "embedding": row["embedding"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _fts_table_exists(connection: sqlite3.Connection) -> bool:
        row = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'documents_fts'"
        ).fetchone()
        return row is not None

    @staticmethod
    def _index_fts_row(connection: sqlite3.Connection, sha256: str, title: str, body: str) -> None:
        if not _FTS5:
            return
        try:
            connection.execute("DELETE FROM documents_fts WHERE sha256 = ?", (sha256,))
            connection.execute(
                "INSERT INTO documents_fts(sha256, title, body) VALUES (?, ?, ?)",
                (sha256, title, body),
            )
        except sqlite3.OperationalError as exc:
            # A cache file written before the FTS feature must not fail the save;
            # Database.initialize() creates the table and the Kitaplık reindex
            # endpoint fills it on demand.
            logger.debug("FTS indexing skipped for {}: {}", sha256[:12], exc)

    def save_cached_document(
        self, sha256: str, file_path: str, ast_json: str, embedding: bytes | None = None
    ) -> None:
        with self.database.connect() as connection:
            try:
                parsed = json.loads(ast_json)
            except (json.JSONDecodeError, TypeError):
                parsed = None
            title, body = _ast_fts_fields(parsed, file_path)
            connection.execute(
                """
                INSERT INTO documents_cache(sha256, file_path, ast_json, embedding, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(sha256) DO UPDATE SET file_path=excluded.file_path,
                    ast_json=excluded.ast_json, embedding=COALESCE(excluded.embedding, documents_cache.embedding),
                    updated_at=excluded.updated_at
                """,
                (sha256, file_path, ast_json, embedding, datetime.now(timezone.utc).isoformat()),
            )
            self._index_fts_row(connection, sha256, title, body)

    def reindex_full_text(self) -> int:
        """Rebuild the FTS projection from documents_cache; returns indexed documents."""
        if not _FTS5:
            return 0
        with self.database.connect() as connection:
            if not self._fts_table_exists(connection):
                # Self-heal a cache file from before the FTS feature.
                connection.executescript(FTS_SCHEMA)
            rows = connection.execute("SELECT sha256, file_path, ast_json FROM documents_cache").fetchall()
            for row in rows:
                try:
                    parsed = json.loads(row["ast_json"])
                except (json.JSONDecodeError, TypeError):
                    parsed = None
                title, body = _ast_fts_fields(parsed, row["file_path"])
                self._index_fts_row(connection, row["sha256"], title, body)
            return len(rows)

    def fts_status(self) -> tuple[int, int, bool]:
        """(documents, fts_indexed, fts_available) for the Kitaplık status header."""
        with self.database.connect() as connection:
            documents = int(connection.execute("SELECT COUNT(*) FROM documents_cache").fetchone()[0])
            indexed = 0
            if _FTS5 and self._fts_table_exists(connection):
                indexed = int(connection.execute("SELECT COUNT(*) FROM documents_fts").fetchone()[0])
        return documents, indexed, _FTS5

    def search_full_text(self, query: str, limit: int = 20) -> list[dict[str, Any]]:
        """BM25-ordered FTS5 hits; empty result set when the index is unavailable."""
        if not _FTS5:
            return self._search_full_text_like(query, limit)
        match = _fts_match_query(query)
        if not match:
            return []
        with self.database.connect() as connection:
            try:
                rows = connection.execute(
                    """
                    SELECT documents_fts.sha256 AS sha256, documents_cache.file_path AS file_path,
                           snippet(documents_fts, -1, char(1), char(2), '…', 12) AS snippet,
                           bm25(documents_fts) AS bm25_rank, documents_cache.updated_at AS updated_at
                    FROM documents_fts
                    JOIN documents_cache ON documents_cache.sha256 = documents_fts.sha256
                    WHERE documents_fts MATCH ?
                    ORDER BY bm25_rank
                    LIMIT ?
                    """,
                    (match, limit),
                ).fetchall()
            except sqlite3.OperationalError as exc:
                logger.warning("FTS5 query failed ({}); falling back to LIKE search", exc)
                rows = []
        if not rows:
            return self._search_full_text_like(query, limit)
        # The stored body is folded, so rebuild snippets from the raw AST later
        # keeps the visible text unchanged; yet for speed we surface the FTS text.
        return [dict(row) for row in rows]

    def _search_full_text_like(self, query: str, limit: int) -> list[dict[str, Any]]:
        """Fallback for SQLite builds without FTS5: raw LIKE over cached AST JSON."""
        needle = f"%{_fts_fold(query).strip()}%"
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT sha256, file_path, ast_json, updated_at FROM documents_cache
                WHERE ast_json LIKE ? ESCAPE '\\'
                ORDER BY updated_at DESC LIMIT ?
                """,
                (needle, limit),
            ).fetchall()
        hits: list[dict[str, Any]] = []
        for row in rows:
            try:
                title, body = _ast_fts_fields(json.loads(row["ast_json"]), row["file_path"])
            except (json.JSONDecodeError, TypeError):
                title, body = "", ""
            snippet = ""
            position = body.find(_fts_fold(query))
            if position >= 0:
                start = max(0, position - 60)
                snippet = ("… " if start > 0 else "") + body[start : position + 130]
            hits.append({
                "sha256": row["sha256"],
                "file_path": row["file_path"],
                "snippet": snippet,
                "bm25_rank": 0.0,
                "updated_at": row["updated_at"],
            })
        return hits

    def list_library(self, limit: int = 500) -> list[dict[str, Any]]:
        """Kitaplık rows without materializing every full AST JSON."""
        with self.database.connect() as connection:
            rows = connection.execute(
                """
                SELECT sha256, file_path, updated_at, length(ast_json) AS chars,
                       json_extract(ast_json, '$.title') AS title
                FROM documents_cache
                ORDER BY updated_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        return [dict(row) for row in rows]

    def list_embedding_rows(self) -> list[tuple[str, bytes]]:
        """(sha256, embedding blob) pairs powering dense search lanes."""
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT sha256, embedding FROM documents_cache WHERE embedding IS NOT NULL"
            ).fetchall()
        return [(row["sha256"], row["embedding"]) for row in rows]

    def library_rows_for(self, shas: list[str]) -> dict[str, tuple[str, str]]:
        """sha256 -> (title, file_path) for dense hits missing an FTS row."""
        if not shas:
            return {}
        marks = ",".join("?" for _ in shas)
        with self.database.connect() as connection:
            rows = connection.execute(
                f"""
                SELECT sha256, file_path, json_extract(ast_json, '$.title') AS title
                FROM documents_cache WHERE sha256 IN ({marks})
                """,
                shas,
            ).fetchall()
        return {
            row["sha256"]: (str(row["title"] or ""), str(row["file_path"]))
            for row in rows
        }

    def create_batch(
        self, batch_id: str, root_folder: str, operation_type: str, summary: dict[str, Any]
    ) -> None:
        with self.database.connect() as connection:
            connection.execute(
                "INSERT INTO batches(batch_id, root_folder, operation_type, status, summary_json) VALUES (?, ?, ?, ?, ?)",
                (batch_id, root_folder, operation_type, "planned", json.dumps(summary, ensure_ascii=False)),
            )

    def add_file_operation(
        self, batch_id: str, original_path: str, new_path: str, op_type: str, file_hash: str
    ) -> int:
        with self.database.connect() as connection:
            cursor = connection.execute(
                """INSERT INTO file_operations(batch_id, original_path, new_path, op_type, file_hash)
                   VALUES (?, ?, ?, ?, ?)""",
                (batch_id, original_path, new_path, op_type, file_hash),
            )
            return int(cursor.lastrowid)

    def get_batch(self, batch_id: str) -> dict[str, Any] | None:
        with self.database.connect() as connection:
            row = connection.execute("SELECT * FROM batches WHERE batch_id = ?", (batch_id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["summary_json"] = json.loads(result["summary_json"])
        return result

    def list_batches(self, limit: int = 100) -> list[dict[str, Any]]:
        with self.database.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM batches ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            try:
                item["summary_json"] = json.loads(item["summary_json"])
            except (json.JSONDecodeError, TypeError) as exc:
                logger.warning("Skipping batch {} with corrupt summary: {}", item.get("batch_id"), exc)
                continue
            result.append(item)
        return result

    def get_operations(self, batch_id: str, reverse: bool = False) -> list[sqlite3.Row]:
        direction = "DESC" if reverse else "ASC"
        with self.database.connect() as connection:
            return list(connection.execute(
                f"SELECT * FROM file_operations WHERE batch_id = ? ORDER BY op_id {direction}",
                (batch_id,),
            ).fetchall())

    def set_operation_status(self, op_id: int, status: str) -> None:
        with self.database.connect() as connection:
            cursor = connection.execute(
                "UPDATE file_operations SET status = ? WHERE op_id = ?", (status, op_id)
            )
            if cursor.rowcount != 1:
                raise LookupError(f"File operation {op_id} does not exist")

    def set_batch_status(self, batch_id: str, status: str) -> None:
        with self.database.connect() as connection:
            cursor = connection.execute("UPDATE batches SET status = ? WHERE batch_id = ?", (status, batch_id))
            if cursor.rowcount != 1:
                raise LookupError(f"Batch {batch_id} does not exist")

    def set_batch_summary(self, batch_id: str, summary: dict[str, Any]) -> None:
        with self.database.connect() as connection:
            cursor = connection.execute(
                "UPDATE batches SET summary_json = ? WHERE batch_id = ?",
                (json.dumps(summary, ensure_ascii=False), batch_id),
            )
            if cursor.rowcount != 1:
                raise LookupError(f"Batch {batch_id} does not exist")
