"""Verification suite for Phase 2: Grounded VCET Knowledge Base (RAG) with ChromaDB."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from backend import rag
from backend.main import app
from backend.mcp_server import mcp


@pytest.fixture()
def temp_chroma(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    chroma_dir = tmp_path / "test_chroma"
    monkeypatch.setenv("VCET_CHROMA_DIR", str(chroma_dir))
    return chroma_dir


def test_index_and_in_kb_queries(temp_chroma: Path) -> None:
    idx = rag.index_knowledge_base(chroma_dir=temp_chroma, reset=True)
    assert idx["status"] == "indexed"
    assert idx["chunks_indexed"] >= 10
    assert idx["collection_count"] == idx["chunks_indexed"]

    # Query 1: College / library timings
    q1 = rag.search_knowledge_base("What are the VCET library and office hours?", chroma_dir=temp_chroma)
    assert q1["found"] is True
    assert len(q1["results"]) >= 1
    assert any("timings_and_contact.md" == r["source"] for r in q1["results"])

    # Query 2: Exam Cell location
    q2 = rag.search_knowledge_base("Where is the Exam Cell located and how do I get transcripts?", chroma_dir=temp_chroma)
    assert q2["found"] is True
    assert any("exam_cell.md" == r["source"] for r in q2["results"])

    # Query 3: Counseling & Lab Booking
    q3 = rag.search_knowledge_base("How do students book the AI GPU lab or counseling?", chroma_dir=temp_chroma)
    assert q3["found"] is True
    assert any("counseling_and_labs.md" == r["source"] for r in q3["results"])


def test_out_of_kb_queries_return_found_false(temp_chroma: Path) -> None:
    rag.index_knowledge_base(chroma_dir=temp_chroma, reset=True)

    out_queries = [
        "What is the current price of Bitcoin in USD?",
        "Who won the 2026 FIFA World Cup final?",
        "Does VCET have an Olympic swimming pool on Mars?",
    ]
    for query in out_queries:
        res = rag.search_knowledge_base(query, chroma_dir=temp_chroma)
        assert res["found"] is False, f"Expected found=False for '{query}', got {res}"
        assert res["results"] == []


def test_kb_via_fastapi_and_fastmcp(temp_chroma: Path) -> None:
    rag.index_knowledge_base(chroma_dir=temp_chroma, reset=True)

    with TestClient(app) as client:
        ok_resp = client.get("/api/kb/search", params={"q": "What are the B.E. engineering branches and intake at VCET?"})
        assert ok_resp.status_code == 200
        assert ok_resp.json()["found"] is True

        miss_resp = client.get("/api/kb/search", params={"q": "What is the recipe for chocolate lava cake?"})
        assert miss_resp.status_code == 200
        assert miss_resp.json()["found"] is False

    async def _check_mcp() -> None:
        async with Client(mcp) as mcp_client:
            tools = await mcp_client.list_tools()
            assert "search_knowledge_base" in {t.name for t in tools}

            hit = await mcp_client.call_tool("search_knowledge_base", {"query": "Where is Room 108 Exam Cell?"})
            assert hit.data["found"] is True

            miss = await mcp_client.call_tool("search_knowledge_base", {"query": "What is the capital of Mars?"})
            assert miss.data["found"] is False

    asyncio.run(_check_mcp())
