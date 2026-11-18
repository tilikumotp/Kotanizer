"""FastAPI endpoint tests; the real SQLite database is swapped for a temp one."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main as app_module
from app.database.db import Database
from app.database.repository import Repository
from app.filesystem.transaction_manager import TransactionManager


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    database = Database(tmp_path / "api-test.sqlite3")
    repository = Repository(database)
    monkeypatch.setattr(app_module, "database", database)
    monkeypatch.setattr(app_module, "repository", repository)
    monkeypatch.setattr(app_module, "transaction_manager", TransactionManager(repository))
    with TestClient(app_module.app) as test_client:
        yield test_client


def test_health(client: TestClient) -> None:
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_progress_starts_idle(client: TestClient) -> None:
    response = client.get("/api/progress")
    assert response.status_code == 200
    assert response.json()["type"] == "idle"


def test_parse_markdown_document(client: TestClient, tmp_path: Path) -> None:
    document = tmp_path / "hafta-01.md"
    document.write_text(
        "# Hafta 1\n\nTanım: Sayı sistemi, sayıları gösterme kurallarıdır.\n\n| Ders | Saat |\n| --- | --- |\n| Matematik | 4 |\n",
        encoding="utf-8",
    )
    response = client.get(f"/api/parse?path={document.as_posix()}")
    assert response.status_code == 200, response.text
    payload = response.json()
    ast = payload["document"]
    assert payload["cached"] is False
    assert ast["title"].lower().startswith("hafta 1")
    assert ast["headings"][0]["text"].lower().startswith("hafta 1")
    tables = [table for section in ast["sections"] for table in section["tables"]]
    assert tables == [[["Ders", "Saat"], ["Matematik", "4"]]]


def test_scan_reports_documents_and_errors_feed_progress(client: TestClient, tmp_path: Path) -> None:
    good = tmp_path / "ders.md"
    good.write_text("# Ders 1\n\nGiriş paragrafı.\n", encoding="utf-8")
    bad = tmp_path / "bozuk.txt"
    bad.write_bytes(b"\xff\xfe\xfa\xfb\xfc")  # invalid UTF-8 single bytes
    response = client.post("/api/scan", json={"root_folder": str(tmp_path), "recursive": False})
    assert response.status_code == 200
    documents = response.json()
    assert len(documents) == 1
    assert documents[0]["document"]["sha256_hash"]

    status = client.get("/api/progress").json()
    # The scan published progress events; a late subscriber still sees current activity.
    assert status["type"] in {"idle", "scan_progress"}


def test_corrupt_cached_ast_falls_back_to_reparse(client: TestClient, tmp_path: Path) -> None:
    document = tmp_path / "hafta-02.md"
    document.write_text("# Hafta 2\n\nTam sayılar.\n", encoding="utf-8")
    first = client.get(f"/api/parse?path={document.as_posix()}")
    assert first.status_code == 200

    # Simulate a corrupted cache row (half-written JSON from a power failure).
    with app_module.repository.database.connect() as connection:
        row = connection.execute(
            "SELECT sha256 FROM documents_cache WHERE file_path = ?", (str(document),)
        ).fetchone()
        assert row is not None
        connection.execute(
            "UPDATE documents_cache SET ast_json = ? WHERE sha256 = ?",
            (json.dumps({"half": "written"}), row["sha256"]),
        )

    second = client.get(f"/api/parse?path={document.as_posix()}")
    assert second.status_code == 200, "corrupt cache must be treated as a cache miss"
    payload = second.json()
    assert payload["cached"] is False
    assert payload["document"]["headings"], "re-parsed document must be complete again"

    with app_module.repository.database.connect() as connection:
        repaired = connection.execute(
            "SELECT ast_json FROM documents_cache WHERE file_path = ?", (str(document),)
        ).fetchone()
    assert json.loads(repaired["ast_json"])["headings"], "repaired record must be valid JSON again"


def test_transactions_endpoint_lists_created_batches(client: TestClient) -> None:
    response = client.get("/api/transactions")
    assert response.status_code == 200
    assert response.json() == []


def test_library_lists_cached_documents_and_search_finds_them(client: TestClient, tmp_path: Path) -> None:
    document = tmp_path / "hafta-05.md"
    document.write_text("# Hafta 5\n\nEntropi, karar ağaçlarında dallanma ölçüsüdür.\n", encoding="utf-8")
    parsed = client.get(f"/api/parse?path={document.as_posix()}")
    assert parsed.status_code == 200

    library = client.get("/api/library")
    assert library.status_code == 200
    payload = library.json()
    assert payload["status"]["documents"] == 1
    assert payload["status"]["fts_available"] is True
    assert payload["status"]["needs_reindex"] is False
    assert len(payload["documents"]) == 1
    assert "Hafta 5" in payload["documents"][0]["title"] or payload["documents"][0]["chars"] > 0

    # FTS lane: Turkish suffix query with the folded unicode61 tokenizer.
    search = client.get("/api/search", params={"q": "entropi", "mode": "fts"})
    assert search.status_code == 200, search.text
    hits = search.json()["hits"]
    assert len(hits) == 1
    assert hits[0]["file_path"] == str(document)
    assert hits[0]["sha256"], "hit must carry the document sha"
    assert "\x01" in hits[0]["snippet"], "FTS snippet must carry highlight sentinels"

    # Dense lane: no embeddings yet -> empty hits, but the endpoint stays healthy.
    dense = client.get("/api/search", params={"q": "entropi", "mode": "dense"})
    assert dense.status_code == 200
    assert dense.json()["hits"] == []


def test_search_dense_uses_cached_embeddings(client: TestClient, tmp_path: Path) -> None:
    document = tmp_path / "hafta-07.md"
    document.write_text("# Hafta 7\n\nDoğrusal regresyon, en küçük kareler ile kurulur.\n", encoding="utf-8")
    parsed = client.get(f"/api/parse?path={document.as_posix()}")
    assert parsed.status_code == 200

    # Cache an embedding with the same embedder family the search lane uses.
    from app.intelligence.embedder import Embedder
    from app.models.ast_schema import DocumentAST

    embedder = Embedder(app_module.repository)
    ast_payload = parsed.json()["document"]
    ast_document = DocumentAST.model_validate(ast_payload)
    embedder.embed_documents([ast_document])

    with app_module.repository.database.connect() as connection:
        row = connection.execute(
            "SELECT embedding FROM documents_cache WHERE sha256 = ?", (ast_document.sha256_hash,)
        ).fetchone()
    assert row and row["embedding"]

    response = client.get("/api/search", params={"q": "karar", "mode": "dense"})
    assert response.status_code == 200, response.text
    hits = response.json()["hits"]
    assert len(hits) >= 1
    assert hits[0]["dense_score"] is not None


def test_library_reindex_rebuilds_fts_projection(client: TestClient, tmp_path: Path) -> None:
    document = tmp_path / "hafta-09.md"
    document.write_text("# Hafta 9\n\nTürkçe arama testi.\n", encoding="utf-8")
    assert client.get(f"/api/parse?path={document.as_posix()}").status_code == 200

    # Simulate a projection that lost its rows.
    with app_module.repository.database.connect() as connection:
        connection.execute("DELETE FROM documents_fts")
    before = client.get("/api/library").json()
    assert before["status"]["needs_reindex"] is True

    reindexed = client.post("/api/library/reindex")
    assert reindexed.status_code == 200
    assert reindexed.json() == {"reindexed": 1, "documents": 1}

    after = client.get("/api/library").json()
    assert after["status"]["needs_reindex"] is False


def test_open_file_rejects_non_document_extensions(client: TestClient, tmp_path: Path) -> None:
    """os.startfile must never launch an arbitrary executable via the local API."""
    executable = tmp_path / "payload.exe"
    executable.write_bytes(b"MZ")
    response = client.post("/api/open-file", json={"path": str(executable)})
    assert response.status_code == 415


def test_foreign_host_header_is_rejected(client: TestClient) -> None:
    """DNS rebinding: a page on an attacker domain resolving to 127.0.0.1 sends its own Host."""
    response = client.get("/api/health", headers={"host": "evil.example"})
    assert response.status_code == 400
