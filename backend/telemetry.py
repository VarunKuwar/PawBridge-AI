"""Per-call telemetry, cost accounting (USD & INR), and observability aggregations."""

from __future__ import annotations

import json
import math
from typing import Any

from sqlalchemy import select

from backend.database import get_db_session
from backend.db_models import CallLog

USD_TO_INR = 84.5

# Unit pricing estimates (production benchmarks)
STT_USD_PER_SECOND = 0.0043 / 60.0        # Deepgram Nova-2/3 streaming
TTS_USD_PER_CHAR = 0.038 / 1000.0         # Cartesia Sonic streaming

LLM_PRICING_PER_1M = {
    "gemini-2.5-flash": {"in": 0.15, "out": 0.60},
    "gemini-2.5-pro": {"in": 1.25, "out": 5.00},
    "gpt-4o-mini": {"in": 0.15, "out": 0.60},
    "gpt-4o": {"in": 2.50, "out": 10.00},
    "mock-fast": {"in": 0.15, "out": 0.60},
    "mock-strong": {"in": 1.25, "out": 5.00},
}


def compute_call_cost_breakdown(
    *,
    stt_seconds: float,
    llm_tokens_in: int,
    llm_tokens_out: int,
    tts_chars: int,
    model_route_log: list[dict[str, Any]] | None = None,
) -> dict[str, float]:
    """Compute itemized STT, LLM, TTS, and total call costs in USD and INR."""
    stt_cost = max(0.0, stt_seconds) * STT_USD_PER_SECOND
    tts_cost = max(0, tts_chars) * TTS_USD_PER_CHAR

    # If turn-level token/model logs exist, compute exact weighted LLM cost
    llm_cost = 0.0
    if model_route_log and any("tokens_in" in t or "tokens_out" in t for t in model_route_log):
        for turn in model_route_log:
            model_name = str(turn.get("model", "gemini-2.5-flash"))
            rates = LLM_PRICING_PER_1M.get(model_name, LLM_PRICING_PER_1M["gemini-2.5-flash"])
            t_in = int(turn.get("tokens_in", 0))
            t_out = int(turn.get("tokens_out", 0))
            llm_cost += (t_in / 1_000_000.0) * rates["in"] + (t_out / 1_000_000.0) * rates["out"]
    else:
        rates = LLM_PRICING_PER_1M["gemini-2.5-flash"]
        if model_route_log:
            first_model = str(model_route_log[0].get("model", "gemini-2.5-flash"))
            rates = LLM_PRICING_PER_1M.get(first_model, rates)
        llm_cost = (max(0, llm_tokens_in) / 1_000_000.0) * rates["in"] + (
            max(0, llm_tokens_out) / 1_000_000.0
        ) * rates["out"]

    total_usd = stt_cost + llm_cost + tts_cost
    return {
        "stt_cost_usd": round(stt_cost, 6),
        "llm_cost_usd": round(llm_cost, 6),
        "tts_cost_usd": round(tts_cost, 6),
        "total_cost_usd": round(total_usd, 6),
        "total_cost_inr": round(total_usd * USD_TO_INR, 4),
    }


def record_call_log(
    *,
    session_id: str,
    transcript: list[dict[str, Any]],
    intent: str,
    outcome: str,
    p95_latency_ms: float,
    stt_seconds: float,
    llm_tokens_in: int,
    llm_tokens_out: int,
    tts_chars: int,
    model_route_log: list[dict[str, Any]],
    total_cost_usd: float | None = None,
) -> dict[str, Any]:
    """Persist or update a CallLog row in the database."""
    if total_cost_usd is None or total_cost_usd <= 0:
        breakdown = compute_call_cost_breakdown(
            stt_seconds=stt_seconds,
            llm_tokens_in=llm_tokens_in,
            llm_tokens_out=llm_tokens_out,
            tts_chars=tts_chars,
            model_route_log=model_route_log,
        )
        total_cost_usd = breakdown["total_cost_usd"]

    with get_db_session() as db:
        existing = db.scalar(select(CallLog).where(CallLog.session_id == session_id))
        if existing:
            existing.transcript_json = json.dumps(transcript, ensure_ascii=False)
            existing.intent = intent
            existing.outcome = outcome
            existing.p95_latency_ms = p95_latency_ms
            existing.stt_seconds = stt_seconds
            existing.llm_tokens_in = llm_tokens_in
            existing.llm_tokens_out = llm_tokens_out
            existing.tts_chars = tts_chars
            existing.total_cost_usd = total_cost_usd
            existing.model_route_log = json.dumps(model_route_log, ensure_ascii=False)
            db.commit()
            db.refresh(existing)
            row = existing
        else:
            row = CallLog(
                session_id=session_id,
                transcript_json=json.dumps(transcript, ensure_ascii=False),
                intent=intent,
                outcome=outcome,
                p95_latency_ms=p95_latency_ms,
                stt_seconds=stt_seconds,
                llm_tokens_in=llm_tokens_in,
                llm_tokens_out=llm_tokens_out,
                tts_chars=tts_chars,
                total_cost_usd=total_cost_usd,
                model_route_log=json.dumps(model_route_log, ensure_ascii=False),
            )
            db.add(row)
            db.commit()
            db.refresh(row)
        return serialize_call_log(row)


def serialize_call_log(row: CallLog) -> dict[str, Any]:
    try:
        transcript = json.loads(row.transcript_json or "[]")
    except json.JSONDecodeError:
        transcript = []
    try:
        routes = json.loads(row.model_route_log or "[]")
    except json.JSONDecodeError:
        routes = []

    breakdown = compute_call_cost_breakdown(
        stt_seconds=row.stt_seconds,
        llm_tokens_in=row.llm_tokens_in,
        llm_tokens_out=row.llm_tokens_out,
        tts_chars=row.tts_chars,
        model_route_log=routes,
    )
    return {
        "id": row.id,
        "session_id": row.session_id,
        "transcript": transcript,
        "intent": row.intent,
        "outcome": row.outcome,
        "p95_latency_ms": round(row.p95_latency_ms, 1),
        "stt_seconds": round(row.stt_seconds, 2),
        "llm_tokens_in": row.llm_tokens_in,
        "llm_tokens_out": row.llm_tokens_out,
        "tts_chars": row.tts_chars,
        "total_cost_usd": round(row.total_cost_usd, 6),
        "total_cost_inr": round(row.total_cost_usd * USD_TO_INR, 4),
        "cost_breakdown": breakdown,
        "model_route_log": routes,
        "created_at": row.created_at.isoformat() if row.created_at else "",
    }


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * pct
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return ordered[int(idx)]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo)


def get_observability_summary() -> dict[str, Any]:
    """Compute live Observability & Cost Dashboard metrics across all recorded calls."""
    with get_db_session() as db:
        rows = db.scalars(select(CallLog).order_by(CallLog.created_at.desc())).all()
        calls = [serialize_call_log(r) for r in rows]

    total_calls = len(calls)
    resolved_calls = [c for c in calls if c["outcome"] == "resolved"]
    escalated_calls = [c for c in calls if c["outcome"] == "escalated"]
    failed_calls = [c for c in calls if c["outcome"] == "failed"]

    total_cost_usd = sum(c["total_cost_usd"] for c in calls)
    total_stt_usd = sum(c["cost_breakdown"]["stt_cost_usd"] for c in calls)
    total_llm_usd = sum(c["cost_breakdown"]["llm_cost_usd"] for c in calls)
    total_tts_usd = sum(c["cost_breakdown"]["tts_cost_usd"] for c in calls)

    resolved_count = len(resolved_calls)
    cost_per_resolved_usd = (total_cost_usd / resolved_count) if resolved_count > 0 else total_cost_usd
    cost_per_resolved_inr = cost_per_resolved_usd * USD_TO_INR

    latencies = [c["p95_latency_ms"] for c in calls if c["p95_latency_ms"] > 0]
    turn_latencies: list[float] = []
    fast_turns = 0
    strong_turns = 0
    for c in calls:
        for turn in c["model_route_log"]:
            if isinstance(turn, dict):
                if "latency_ms" in turn:
                    turn_latencies.append(float(turn["latency_ms"]))
                if turn.get("complexity") == "complex" or "pro" in str(turn.get("model", "")) or turn.get("model") == "gpt-4o":
                    strong_turns += 1
                else:
                    fast_turns += 1

    latency_samples = turn_latencies if turn_latencies else latencies
    p50_ms = _percentile(latency_samples, 0.50)
    p95_ms = _percentile(latency_samples, 0.95)

    return {
        "total_calls": total_calls,
        "resolved_count": resolved_count,
        "escalated_count": len(escalated_calls),
        "failed_count": len(failed_calls),
        "resolution_rate_pct": round((resolved_count / total_calls) * 100, 1) if total_calls else 0.0,
        "p50_latency_ms": round(p50_ms, 1),
        "p95_latency_ms": round(p95_ms, 1),
        "total_cost_usd": round(total_cost_usd, 6),
        "total_cost_inr": round(total_cost_usd * USD_TO_INR, 2),
        "cost_per_resolved_call_usd": round(cost_per_resolved_usd, 6),
        "cost_per_resolved_call_inr": round(cost_per_resolved_inr, 4),
        "cost_breakdown_usd": {
            "stt": round(total_stt_usd, 6),
            "llm": round(total_llm_usd, 6),
            "tts": round(total_tts_usd, 6),
        },
        "model_routing": {
            "fast_turns": fast_turns,
            "strong_turns": strong_turns,
        },
        "calls": calls,
    }
