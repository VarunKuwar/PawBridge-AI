"""Grounded Hybrid RAG Knowledge Base with strict confidence threshold & atomic snapshots."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path
from threading import Lock
from typing import Any

import shutil

from backend.config import IS_VERCEL, PROJECT_ROOT, settings


class _OkapiBM25:
    """Lightweight pure-Python Okapi BM25 scorer (avoids heavy numpy dependency on serverless)."""

    def __init__(self, corpus: list[list[str]], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1 = k1
        self.b = b
        self.corpus_size = len(corpus)
        self.doc_freqs: list[Counter[str]] = [Counter(doc) for doc in corpus]
        self.doc_lens = [len(doc) for doc in corpus]
        self.avgdl = (sum(self.doc_lens) / self.corpus_size) if self.corpus_size else 1.0
        df: Counter[str] = Counter()
        for freqs in self.doc_freqs:
            for term in freqs:
                df[term] += 1
        self.idf = {
            term: math.log(self.corpus_size - freq + 0.5) - math.log(freq + 0.5)
            for term, freq in df.items()
        }

    def get_scores(self, query_tokens: list[str]) -> list[float]:
        scores: list[float] = []
        for idx, freqs in enumerate(self.doc_freqs):
            dl = self.doc_lens[idx]
            score = 0.0
            for q in query_tokens:
                if q not in freqs:
                    continue
                idf = max(self.idf.get(q, 0.0), 0.0)
                tf = freqs[q]
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / max(self.avgdl, 1e-6)))
                score += idf * (tf * (self.k1 + 1.0)) / max(denom, 1e-6)
            scores.append(score)
        return scores

DEFAULT_KB_PATH = Path(settings.kb_storage_dir) / "shelter_policies.json"
if not DEFAULT_KB_PATH.is_absolute():
    DEFAULT_KB_PATH = PROJECT_ROOT / DEFAULT_KB_PATH

if IS_VERCEL:
    _vercel_kb = Path("/tmp/shelter_policies.json")
    if not _vercel_kb.exists() and DEFAULT_KB_PATH.exists():
        shutil.copyfile(DEFAULT_KB_PATH, _vercel_kb)
    DEFAULT_KB_PATH = _vercel_kb

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "to", "of", "and", "or",
    "in", "on", "at", "for", "with", "do", "does", "did", "can", "could", "i",
    "me", "my", "you", "your", "we", "what", "when", "where", "how", "much",
    "many", "have", "has", "if", "about", "from", "there", "any", "please",
    "kya", "hai", "hain", "mujhe", "ka", "ki", "ke", "ko", "mein", "se",
}

_kb_lock = Lock()


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]


def _char_ngrams(text: str, n: int = 3) -> Counter[str]:
    cleaned = re.sub(r"[^a-z0-9 ]+", " ", (text or "").lower()).strip()
    if len(cleaned) < n:
        return Counter([cleaned]) if cleaned else Counter()
    return Counter(cleaned[i : i + n] for i in range(len(cleaned) - n + 1))


def _cosine_counter(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    common = set(a.keys()) & set(b.keys())
    if not common:
        return 0.0
    dot = sum(a[k] * b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in a.values()))
    norm_b = math.sqrt(sum(v * v for v in b.values()))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def load_kb_entries(kb_path: Path | None = None) -> list[dict[str, Any]]:
    """Load official shelter policy entries from disk."""
    path = kb_path or DEFAULT_KB_PATH
    if not path.exists():
        return []
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, list) else []


def save_kb_entries(entries: list[dict[str, Any]], kb_path: Path | None = None) -> None:
    """Atomically write KB entries to disk."""
    path = kb_path or DEFAULT_KB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    with tmp_path.open("w", encoding="utf-8") as f:
        json.dump(entries, f, indent=2, ensure_ascii=False)
    tmp_path.replace(path)


def get_kb_snapshot(kb_path: Path | None = None) -> str:
    """Return JSON string snapshot of current KB for rollback support."""
    with _kb_lock:
        return json.dumps(load_kb_entries(kb_path), ensure_ascii=False)


def restore_kb_snapshot(snapshot_json: str, kb_path: Path | None = None) -> int:
    """Restore KB entries from a saved JSON snapshot."""
    entries = json.loads(snapshot_json)
    if not isinstance(entries, list):
        raise ValueError("Invalid KB snapshot format")
    with _kb_lock:
        save_kb_entries(entries, kb_path)
    return len(entries)


def deploy_kb_entry(new_entry: dict[str, Any], kb_path: Path | None = None) -> dict[str, Any]:
    """Append or update a KB entry atomically, returning the previous snapshot."""
    with _kb_lock:
        entries = load_kb_entries(kb_path)
        prev_snapshot = json.dumps(entries, ensure_ascii=False)
        entry_id = new_entry.get("id")
        updated = False
        for idx, existing in enumerate(entries):
            if existing.get("id") == entry_id:
                entries[idx] = new_entry
                updated = True
                break
        if not updated:
            entries.append(new_entry)
        save_kb_entries(entries, kb_path)
        return {"previous_snapshot": prev_snapshot, "total_entries": len(entries)}


def search_kb(
    query: str,
    *,
    top_k: int = 3,
    threshold: float | None = None,
    extra_entries: list[dict[str, Any]] | None = None,
    kb_path: Path | None = None,
) -> dict[str, Any]:
    """
    Hybrid BM25 + token/char-ngram RAG search with strict confidence threshold.
    Returns status='NO_KB_MATCH' when query lacks grounded support (anti-hallucination guard).
    """
    thresh = threshold if threshold is not None else settings.kb_similarity_threshold
    with _kb_lock:
        entries = load_kb_entries(kb_path)
    if extra_entries:
        entries = entries + list(extra_entries)

    if not entries or not (query or "").strip():
        return {
            "status": "NO_KB_MATCH",
            "confidence": 0.0,
            "threshold": thresh,
            "matches": [],
            "message": "No verified shelter policy matches this query.",
        }

    q_tokens = _tokenize(query)
    if not q_tokens:
        return {
            "status": "NO_KB_MATCH",
            "confidence": 0.0,
            "threshold": thresh,
            "matches": [],
            "message": "Query contained no searchable terms.",
        }

    # Build corpus tokens & char-ngram vectors
    corpus_docs: list[list[str]] = []
    doc_vectors: list[Counter[str]] = []
    doc_kw_sets: list[set[str]] = []

    for entry in entries:
        kw_list = [str(k).lower() for k in entry.get("keywords", [])]
        full_text = f"{entry.get('title', '')} {' '.join(kw_list)} {entry.get('content', '')}"
        tokens = _tokenize(full_text)
        corpus_docs.append(tokens if tokens else ["empty"])
        doc_vectors.append(_char_ngrams(full_text, n=3))
        doc_kw_sets.append(set(_tokenize(" ".join(kw_list) + " " + entry.get("title", ""))))

    bm25 = _OkapiBM25(corpus_docs)
    bm25_raw = bm25.get_scores(q_tokens)
    max_bm25 = max(float(max(bm25_raw)), 1e-6)

    q_vec = _char_ngrams(" ".join(q_tokens), n=3)
    q_token_set = set(q_tokens)

    scored: list[dict[str, Any]] = []
    for idx, entry in enumerate(entries):
        doc_tokens = set(corpus_docs[idx])
        exact_overlap = len(q_token_set & doc_tokens) / max(len(q_token_set), 1)
        kw_overlap = len(q_token_set & doc_kw_sets[idx]) / max(len(q_token_set), 1)
        bm25_norm = min(float(bm25_raw[idx]) / max(max_bm25, 2.5), 1.0)
        ngram_sim = _cosine_counter(q_vec, doc_vectors[idx])

        # Require at least one meaningful non-generic domain token match so random topics
        # (like "exotic reptile boarding" or "cryptocurrency") never falsely clear threshold.
        if exact_overlap == 0.0 and kw_overlap == 0.0:
            combined = 0.15 * ngram_sim
        else:
            combined = (
                0.42 * exact_overlap
                + 0.25 * kw_overlap
                + 0.20 * bm25_norm
                + 0.13 * ngram_sim
            )

        scored.append(
            {
                "id": entry.get("id"),
                "title": entry.get("title"),
                "category": entry.get("category"),
                "content": entry.get("content"),
                "confidence": round(float(combined), 4),
                "exact_overlap": round(exact_overlap, 4),
            }
        )

    scored.sort(key=lambda x: x["confidence"], reverse=True)
    top_matches = [m for m in scored[:top_k] if m["confidence"] >= thresh]

    if not top_matches:
        best_conf = scored[0]["confidence"] if scored else 0.0
        return {
            "status": "NO_KB_MATCH",
            "confidence": best_conf,
            "threshold": thresh,
            "matches": [],
            "message": "No verified shelter policy matches this query. Do not guess or invent policies.",
        }

    return {
        "status": "KB_MATCH",
        "confidence": top_matches[0]["confidence"],
        "threshold": thresh,
        "matches": top_matches,
        "answer": top_matches[0]["content"],
    }
