"""Grounded VCET Knowledge Base (RAG) powered by local ChromaDB."""

from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from typing import Any

import chromadb
from chromadb.utils import embedding_functions

from backend.config import PROJECT_ROOT

DEFAULT_KB_DIR = PROJECT_ROOT / "knowledge_base"
DEFAULT_CHROMA_DIR = PROJECT_ROOT / "chroma_db"
COLLECTION_NAME = "vcet_knowledge_base"
DEFAULT_SIMILARITY_THRESHOLD = float(os.getenv("KB_SIMILARITY_THRESHOLD", "0.32"))


def get_kb_dir(override: str | Path | None = None) -> Path:
    if override is not None:
        return Path(override)
    env_dir = os.getenv("VCET_KB_DIR")
    return Path(env_dir) if env_dir else DEFAULT_KB_DIR


def get_chroma_dir(override: str | Path | None = None) -> Path:
    if override is not None:
        return Path(override)
    env_dir = os.getenv("VCET_CHROMA_DIR")
    return Path(env_dir) if env_dir else DEFAULT_CHROMA_DIR


def _split_markdown(text: str, source: str) -> list[dict[str, Any]]:
    """Split a Markdown document into section-level chunks preserving top title."""
    lines = text.splitlines()
    doc_title = ""
    for line in lines:
        if line.startswith("# "):
            doc_title = line[2:].strip()
            break

    sections = re.split(r"(?=^##\s+)", text, flags=re.MULTILINE)
    chunks: list[dict[str, Any]] = []

    for idx, section in enumerate(sections):
        cleaned = section.strip()
        if not cleaned or (cleaned.startswith("# ") and "\n" not in cleaned):
            continue

        heading = doc_title
        first_line = cleaned.splitlines()[0]
        if first_line.startswith("## "):
            heading = f"{doc_title} - {first_line[3:].strip()}" if doc_title else first_line[3:].strip()
        elif not first_line.startswith("# ") and doc_title:
            cleaned = f"# {doc_title}\n{cleaned}"

        if doc_title and not cleaned.startswith(f"# {doc_title}") and first_line.startswith("## "):
            cleaned = f"{doc_title}\n{cleaned}"

        chunk_id = hashlib.sha256(f"{source}:{idx}:{cleaned}".encode("utf-8")).hexdigest()[:16]
        chunks.append(
            {
                "id": f"{Path(source).stem}_{idx}_{chunk_id}",
                "text": cleaned,
                "metadata": {
                    "source": source,
                    "heading": heading or Path(source).stem,
                },
            }
        )

    return chunks


def _load_kb_chunks(kb_dir: Path) -> list[dict[str, Any]]:
    """Load and chunk all Markdown and JSON documents from knowledge_base/."""
    chunks: list[dict[str, Any]] = []
    if not kb_dir.exists():
        return chunks

    for path in sorted(kb_dir.iterdir()):
        if path.suffix.lower() == ".md":
            content = path.read_text(encoding="utf-8")
            chunks.extend(_split_markdown(content, path.name))
        elif path.suffix.lower() == ".json":
            raw = json.loads(path.read_text(encoding="utf-8"))
            items = raw if isinstance(raw, list) else [raw]
            for idx, item in enumerate(items):
                text = json.dumps(item, ensure_ascii=False, indent=2) if isinstance(item, dict) else str(item)
                chunk_id = hashlib.sha256(f"{path.name}:{idx}:{text}".encode("utf-8")).hexdigest()[:16]
                chunks.append(
                    {
                        "id": f"{path.stem}_{idx}_{chunk_id}",
                        "text": text,
                        "metadata": {
                            "source": path.name,
                            "heading": item.get("title", path.stem) if isinstance(item, dict) else path.stem,
                        },
                    }
                )
    return chunks


def _get_collection(chroma_dir: Path, reset: bool = False):
    chroma_dir.mkdir(parents=True, exist_ok=True)
    client = chromadb.PersistentClient(path=str(chroma_dir))
    ef = embedding_functions.DefaultEmbeddingFunction()

    if reset:
        try:
            client.delete_collection(name=COLLECTION_NAME)
        except Exception:
            pass

    return client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=ef,
        metadata={"hnsw:space": "cosine"},
    )


def index_knowledge_base(
    kb_dir: str | Path | None = None,
    chroma_dir: str | Path | None = None,
    reset: bool = True,
) -> dict[str, Any]:
    """Index all documents from knowledge_base/ into local ChromaDB."""
    resolved_kb = get_kb_dir(kb_dir)
    resolved_chroma = get_chroma_dir(chroma_dir)
    chunks = _load_kb_chunks(resolved_kb)

    collection = _get_collection(resolved_chroma, reset=reset)
    if chunks:
        collection.upsert(
            ids=[c["id"] for c in chunks],
            documents=[c["text"] for c in chunks],
            metadatas=[c["metadata"] for c in chunks],
        )

    return {
        "status": "indexed",
        "kb_dir": str(resolved_kb),
        "chroma_dir": str(resolved_chroma),
        "chunks_indexed": len(chunks),
        "collection_count": collection.count(),
    }


def search_knowledge_base(
    query: str,
    top_k: int = 3,
    min_similarity: float | None = None,
    kb_dir: str | Path | None = None,
    chroma_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Search VCET knowledge base with strict cosine similarity threshold."""
    clean_query = query.strip()
    threshold = DEFAULT_SIMILARITY_THRESHOLD if min_similarity is None else float(min_similarity)

    if not clean_query:
        return {
            "found": False,
            "query": query,
            "threshold": threshold,
            "results": [],
            "message": "Empty query provided.",
        }

    resolved_kb = get_kb_dir(kb_dir)
    resolved_chroma = get_chroma_dir(chroma_dir)
    collection = _get_collection(resolved_chroma, reset=False)

    if collection.count() == 0:
        index_knowledge_base(kb_dir=resolved_kb, chroma_dir=resolved_chroma, reset=False)
        collection = _get_collection(resolved_chroma, reset=False)

    total_docs = collection.count()
    if total_docs == 0:
        return {
            "found": False,
            "query": clean_query,
            "threshold": threshold,
            "results": [],
            "message": "Knowledge base is empty.",
        }

    res = collection.query(
        query_texts=[clean_query],
        n_results=min(top_k, total_docs),
        include=["documents", "metadatas", "distances"],
    )

    docs = res.get("documents", [[]])[0]
    metas = res.get("metadatas", [[]])[0]
    dists = res.get("distances", [[]])[0]

    passing: list[dict[str, Any]] = []
    best_similarity = 0.0

    for doc, meta, dist in zip(docs, metas, dists):
        similarity = round(1.0 - float(dist), 4)
        if similarity > best_similarity:
            best_similarity = similarity
        if similarity >= threshold:
            passing.append(
                {
                    "source": meta.get("source", "unknown"),
                    "heading": meta.get("heading", ""),
                    "similarity": similarity,
                    "content": doc,
                }
            )

    if not passing:
        return {
            "found": False,
            "query": clean_query,
            "threshold": threshold,
            "best_similarity": round(best_similarity, 4),
            "results": [],
            "message": "I do not have verified information about that in the VCET knowledge base.",
        }

    return {
        "found": True,
        "query": clean_query,
        "threshold": threshold,
        "top_similarity": passing[0]["similarity"],
        "results": passing,
        "context": "\n\n---\n\n".join(item["content"] for item in passing),
    }


if __name__ == "__main__":
    summary = index_knowledge_base(reset=True)
    print("Indexed VCET Knowledge Base:", summary)
