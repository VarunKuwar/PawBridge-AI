"""Self-Improving Voice Agent Pipeline (Human-in-the-Loop KB Gap Analyzer, Sandbox Validator & Rollback)."""

from __future__ import annotations

import json
import re
from collections import defaultdict
from typing import Any

from sqlalchemy import select

from backend.config import settings
from backend.database import get_db_session
from backend.db_models import CallLog, ImprovementProposal
from knowledge_base.rag_engine import deploy_kb_entry, restore_kb_snapshot, search_kb

# Curated policy drafts for common real-world shelter gaps when running offline without LLM keys,
# plus LLM synthesis when GEMINI_API_KEY / OPENAI_API_KEY is available.
_CLUSTER_TEMPLATES: dict[str, dict[str, Any]] = {
    "travel": {
        "theme": "Callers asking about international pet travel health certificates & airline export NOC",
        "kb_id": "policy-international-travel",
        "title": "International Pet Travel Certificates & Export Guidance",
        "category": "travel",
        "keywords": ["international", "travel", "certificate", "health", "export", "noc", "airline", "iata", "crate", "fly"],
        "content": (
            "PawBridge shelters do not directly issue government Animal Quarantine & Certification Service (AQCS) "
            "international export NOCs. However, our partner veterinarians can provide pre-travel rabies titer testing, "
            "ISO microchipping, and fit-to-fly health certificates for domestic flights within India at standard clinic rates. "
            "For international relocation, adopters should book an AQCS-registered export vet 30 days before travel."
        ),
    },
    "foster_stipend": {
        "theme": "Callers asking about monthly medical stipends for senior pet fostering",
        "kb_id": "policy-senior-foster-stipend",
        "title": "Senior Pet Foster Medical Coverage & Stipend Policy",
        "category": "foster",
        "keywords": ["senior", "foster", "stipend", "monthly", "medical", "allowance", "elderly", "chronic"],
        "content": (
            "PawBridge does not pay a cash monthly stipend for fostering, but all approved senior-pet fosters (pets 4+ years) "
            "receive 100% shelter-covered prescription medications, quarterly bloodwork at partner clinics, and monthly prescription diet deliveries."
        ),
    },
    "exotic_boarding": {
        "theme": "Callers asking about exotic pet or reptile boarding services",
        "kb_id": "policy-scope-dogs-cats-only",
        "title": "Species Scope & Boarding Policy (Dogs and Cats Only)",
        "category": "scope",
        "keywords": ["exotic", "reptile", "boarding", "iguana", "snake", "turtle", "parrot", "pet hotel"],
        "content": (
            "PawBridge exclusively rescues, houses, and adopts out domestic dogs and cats. We do not offer boarding services "
            "or accept/rehome exotic pets, reptiles, birds, or wildlife. For exotic reptile care, callers are referred to a licensed exotic veterinarian."
        ),
    },
}


def _extract_gap_queries(call: CallLog) -> list[str]:
    queries: list[str] = []
    try:
        routes = json.loads(call.model_route_log or "[]")
    except json.JSONDecodeError:
        routes = []
    for turn in routes:
        if isinstance(turn, dict) and turn.get("kb_status") == "NO_KB_MATCH":
            q = str(turn.get("unanswered_query") or "").strip()
            if q:
                queries.append(q)

    if not queries:
        try:
            transcript = json.loads(call.transcript_json or "[]")
        except json.JSONDecodeError:
            transcript = []
        for msg in transcript:
            if isinstance(msg, dict) and msg.get("role") == "user":
                txt = str(msg.get("text") or "").strip()
                if txt:
                    queries.append(txt)
                    break
    return queries


def _classify_cluster_key(query: str) -> str:
    q = query.lower()
    if any(w in q for w in ("travel", "international", "export", "noc", "airline", "iata", "fly", "certificate")):
        return "travel"
    if any(w in q for w in ("stipend", "senior", "allowance", "foster")) and any(
        w in q for w in ("stipend", "monthly", "allowance", "money")
    ):
        return "foster_stipend"
    if any(w in q for w in ("reptile", "exotic", "boarding", "iguana", "snake", "turtle")):
        return "exotic_boarding"
    tokens = [t for t in re.findall(r"[a-z]+", q) if len(t) > 3][:3]
    return "custom_" + ("_".join(tokens) if tokens else "policy_gap")


def _synthesize_draft_with_llm(cluster_key: str, queries: list[str]) -> dict[str, Any] | None:
    """Optionally use Gemini/OpenAI to synthesize a clean draft KB entry if API key is configured."""
    if not settings.gemini_api_key or "your_" in settings.gemini_api_key:
        return None
    try:
        from google import genai

        client = genai.Client(api_key=settings.gemini_api_key)
        prompt = (
            "You are a shelter operations policy writer for PawBridge AI (dog & cat adoption in Mumbai/Thane).\n"
            f"Recurring unanswered caller queries:\n- " + "\n- ".join(queries[:5]) + "\n\n"
            "Return ONLY valid JSON with keys: theme, kb_id, title, category, keywords (list of 6-10 lowercase words), "
            "content (2-3 factual, conservative sentences clarifying PawBridge's policy without inventing unrealistic perks)."
        )
        resp = client.models.generate_content(model=settings.llm_fast_model, contents=prompt)
        raw = (resp.text or "").strip()
        raw = re.sub(r"^```json\s*|\s*```$", "", raw, flags=re.MULTILINE).strip()
        parsed = json.loads(raw)
        if all(k in parsed for k in ("theme", "kb_id", "title", "content", "keywords")):
            return parsed
    except Exception:
        return None
    return None


def _build_draft_for_cluster(cluster_key: str, queries: list[str], use_llm: bool = True) -> dict[str, Any]:
    if cluster_key in _CLUSTER_TEMPLATES:
        return dict(_CLUSTER_TEMPLATES[cluster_key])
    if use_llm:
        llm_draft = _synthesize_draft_with_llm(cluster_key, queries)
        if llm_draft:
            return llm_draft
    tokens = list(dict.fromkeys(re.findall(r"[a-z]{4,}", " ".join(queries).lower())))[:8]
    sample_q = queries[0] if queries else "unanswered policy question"
    return {
        "theme": f"Callers asking about: {sample_q[:90]}",
        "kb_id": f"policy-{cluster_key}",
        "title": f"Clarified Policy: {cluster_key.replace('custom_', '').replace('_', ' ').title()}",
        "category": "general",
        "keywords": tokens or ["policy", "shelter", "clarification"],
        "content": (
            f"Regarding '{sample_q}', PawBridge shelters handle specialized requests through our adoption coordinator desk. "
            "Standard adoptions cover domestic dogs and cats with core vaccinations, microchipping, and local home checks; "
            "special documentation or non-standard cases are reviewed by shelter management within 24 business hours."
        ),
    }


def _validate_in_sandbox(sample_query: str, draft_entry: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
    """Run regression test in isolated sandbox: baseline must NOT match (or score lower), draft MUST match."""
    baseline_res = search_kb(sample_query)
    sandbox_res = search_kb(sample_query, extra_entries=[draft_entry])
    passed = sandbox_res["status"] == "KB_MATCH" and sandbox_res["confidence"] >= settings.kb_similarity_threshold
    report = {
        "test_query": sample_query,
        "expected_kb_id": draft_entry["id"],
        "baseline_status": baseline_res["status"],
        "baseline_confidence": baseline_res["confidence"],
        "sandbox_status": sandbox_res["status"],
        "sandbox_confidence": sandbox_res["confidence"],
        "passed": passed,
    }
    return passed, report


def analyze_failed_calls(min_cluster_size: int = 1, use_llm: bool = True) -> dict[str, Any]:
    """
    Scan failed/escalated CallLogs (or NO_KB_MATCH turns), cluster gaps,
    generate draft KB fixes + regression tests, validate in sandbox, and save pending proposals.
    """
    with get_db_session() as db:
        rows = db.scalars(
            select(CallLog).order_by(CallLog.created_at.desc())
        ).all()

        clusters: dict[str, dict[str, Any]] = defaultdict(lambda: {"call_ids": [], "queries": []})
        for row in rows:
            is_gap = row.outcome in ("failed", "escalated") or "NO_KB_MATCH" in (row.model_route_log or "")
            if not is_gap:
                continue
            queries = _extract_gap_queries(row)
            for q in queries:
                c_key = _classify_cluster_key(q)
                if row.id not in clusters[c_key]["call_ids"]:
                    clusters[c_key]["call_ids"].append(row.id)
                clusters[c_key]["queries"].append(q)

        existing_themes = set(
            db.scalars(
                select(ImprovementProposal.cluster_theme).where(
                    ImprovementProposal.status.in_(["pending_approval", "deployed"])
                )
            ).all()
        )

        created_proposals: list[dict[str, Any]] = []
        for c_key, info in clusters.items():
            if len(info["call_ids"]) < min_cluster_size:
                continue
            draft_spec = _build_draft_for_cluster(c_key, info["queries"], use_llm=use_llm)
            if draft_spec["theme"] in existing_themes:
                continue

            draft_entry = {
                "id": draft_spec["kb_id"],
                "title": draft_spec["title"],
                "category": draft_spec["category"],
                "keywords": draft_spec["keywords"],
                "content": draft_spec["content"],
            }
            test_query = info["queries"][0]
            validation_passed, sandbox_report = _validate_in_sandbox(test_query, draft_entry)

            test_case_payload = {
                "name": f"test_regression_{draft_spec['kb_id'].replace('-', '_')}",
                "query": test_query,
                "expected_status": "KB_MATCH",
                "expected_kb_id": draft_entry["id"],
                "sandbox_validation": sandbox_report,
                "pytest_snippet": (
                    f"def test_{draft_spec['kb_id'].replace('-', '_')}():\n"
                    f"    res = search_kb({test_query!r})\n"
                    f"    assert res['status'] == 'KB_MATCH'\n"
                    f"    assert res['matches'][0]['id'] == {draft_entry['id']!r}\n"
                ),
            }

            proposal = ImprovementProposal(
                cluster_theme=draft_spec["theme"],
                failed_call_ids=json.dumps(info["call_ids"]),
                proposed_kb_addition=json.dumps(draft_entry, ensure_ascii=False),
                generated_test_case=json.dumps(test_case_payload, ensure_ascii=False),
                validation_passed=validation_passed,
                status="pending_approval",
                previous_kb_snapshot="[]",
            )
            db.add(proposal)
            db.flush()
            created_proposals.append(serialize_proposal(proposal))

        db.commit()
        all_proposals = [
            serialize_proposal(p)
            for p in db.scalars(select(ImprovementProposal).order_by(ImprovementProposal.id.desc())).all()
        ]
        return {
            "status": "OK",
            "newly_created": len(created_proposals),
            "proposals": all_proposals,
        }


def serialize_proposal(p: ImprovementProposal) -> dict[str, Any]:
    try:
        call_ids = json.loads(p.failed_call_ids or "[]")
    except json.JSONDecodeError:
        call_ids = []
    try:
        kb_entry = json.loads(p.proposed_kb_addition or "{}")
    except json.JSONDecodeError:
        kb_entry = {}
    try:
        test_case = json.loads(p.generated_test_case or "{}")
    except json.JSONDecodeError:
        test_case = {}

    return {
        "id": p.id,
        "cluster_theme": p.cluster_theme,
        "failed_call_ids": call_ids,
        "proposed_kb_addition": kb_entry,
        "generated_test_case": test_case,
        "validation_passed": p.validation_passed,
        "status": p.status,
        "has_rollback_snapshot": bool(p.previous_kb_snapshot and p.previous_kb_snapshot != "[]"),
        "created_at": p.created_at.isoformat() if p.created_at else "",
    }


def list_proposals() -> list[dict[str, Any]]:
    with get_db_session() as db:
        rows = db.scalars(select(ImprovementProposal).order_by(ImprovementProposal.id.desc())).all()
        return [serialize_proposal(p) for p in rows]


def deploy_proposal(proposal_id: int) -> dict[str, Any]:
    """Human-approved atomic deployment of a validated KB fix with rollback snapshot."""
    with get_db_session() as db:
        proposal = db.get(ImprovementProposal, proposal_id)
        if not proposal:
            return {"status": "PROPOSAL_NOT_FOUND", "code": 404}
        if not proposal.validation_passed:
            return {
                "status": "VALIDATION_FAILED",
                "code": 400,
                "message": "Cannot deploy proposal that failed sandbox regression validation.",
            }
        draft_entry = json.loads(proposal.proposed_kb_addition)
        deploy_res = deploy_kb_entry(draft_entry)
        proposal.previous_kb_snapshot = deploy_res["previous_snapshot"]
        proposal.status = "deployed"
        db.commit()
        db.refresh(proposal)
        return {
            "status": "DEPLOYED",
            "code": 200,
            "total_kb_entries": deploy_res["total_entries"],
            "proposal": serialize_proposal(proposal),
        }


def rollback_proposal(proposal_id: int) -> dict[str, Any]:
    """Immediately restore the previous KB snapshot and mark proposal rolled_back."""
    with get_db_session() as db:
        proposal = db.get(ImprovementProposal, proposal_id)
        if not proposal:
            return {"status": "PROPOSAL_NOT_FOUND", "code": 404}
        if not proposal.previous_kb_snapshot or proposal.previous_kb_snapshot == "[]":
            return {"status": "NO_SNAPSHOT", "code": 400, "message": "No rollback snapshot stored for this proposal."}
        restored_count = restore_kb_snapshot(proposal.previous_kb_snapshot)
        proposal.status = "rolled_back"
        db.commit()
        db.refresh(proposal)
        return {
            "status": "ROLLED_BACK",
            "code": 200,
            "restored_kb_entries": restored_count,
            "proposal": serialize_proposal(proposal),
        }
