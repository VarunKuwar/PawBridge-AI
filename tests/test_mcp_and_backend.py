"""Direct unit & integration tests for FastMCP 9 tools, DB locking, RAG thresholds & Self-Improving Loop."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from backend import improvement_engine, workflows
from backend.config import update_fault_state
from backend.database import configure_database
from backend.seed import seed_database
from knowledge_base.rag_engine import get_kb_snapshot, restore_kb_snapshot, search_kb
from mcp_server.server import TOOL_REGISTRY, invoke_mcp_tool


@pytest.fixture()
def isolated_db(tmp_path: Path):
    db_file = tmp_path / "test_pawbridge.db"
    configure_database(f"sqlite:///{db_file.as_posix()}")
    seed_database(force_reset=True)
    update_fault_state(
        simulate_api_timeout=False,
        simulate_slot_conflict=False,
        simulate_transfer_failure=False,
    )
    yield db_file
    update_fault_state(
        simulate_api_timeout=False,
        simulate_slot_conflict=False,
        simulate_transfer_failure=False,
    )


def test_all_nine_mcp_tools_registered():
    expected = {
        "search_shelter_kb",
        "search_adoptable_pets",
        "verify_adopter_identity",
        "check_visit_slots",
        "book_shelter_visit",
        "reschedule_shelter_visit",
        "cancel_shelter_visit",
        "get_application_status",
        "handoff_to_human_coordinator",
    }
    assert expected.issubset(set(TOOL_REGISTRY.keys()))


def test_rag_grounded_vs_out_of_kb():
    hit = asyncio.run(invoke_mcp_tool("search_shelter_kb", query="What are the visiting hours and adoption fee for dogs?"))
    assert hit["status"] == "KB_MATCH"
    assert hit["confidence"] >= 0.28

    miss = asyncio.run(invoke_mcp_tool("search_shelter_kb", query="Do you offer exotic reptile iguana boarding?"))
    assert miss["status"] == "NO_KB_MATCH"
    assert miss["matches"] == []


def test_mcp_booking_reschedule_cancel_and_authz(isolated_db):
    # Verify Adopter 1 (Aarav) & Adopter 2 (Priya)
    auth1 = asyncio.run(invoke_mcp_tool("verify_adopter_identity", phone="+919820111001", pin="1234"))
    assert auth1["verified"] is True
    token1 = auth1["session_auth_token"]

    auth2 = asyncio.run(invoke_mcp_tool("verify_adopter_identity", phone="+919820111002", pin="2345"))
    assert auth2["verified"] is True
    token2 = auth2["session_auth_token"]

    # Search small vaccinated dogs
    pets = asyncio.run(
        invoke_mcp_tool("search_adoptable_pets", species="dog", size="small", vaccinated_only=True)
    )
    assert pets["count"] >= 2
    pet_id = pets["pets"][0]["id"]

    # Check slots & book
    slots = asyncio.run(invoke_mcp_tool("check_visit_slots", pet_id=pet_id))
    assert slots["count"] >= 2
    slot_a = slots["slots"][0]["id"]
    slot_b = slots["slots"][1]["id"]

    booked = asyncio.run(
        invoke_mcp_tool("book_shelter_visit", session_auth_token=token1, pet_id=pet_id, slot_id=slot_a)
    )
    assert booked["status"] == "CONFIRMED"
    code = booked["booking_code"]
    assert code.startswith("PAW-")

    # Second adopter trying to book same slot gets SLOT_UNAVAILABLE
    double_book = asyncio.run(
        invoke_mcp_tool("book_shelter_visit", session_auth_token=token2, pet_id=pet_id, slot_id=slot_a)
    )
    assert double_book["status"] == "SLOT_UNAVAILABLE"

    # Second adopter trying to reschedule/cancel Adopter 1's booking gets 403
    unauth_resched = asyncio.run(
        invoke_mcp_tool(
            "reschedule_shelter_visit",
            session_auth_token=token2,
            booking_code=code,
            new_slot_id=slot_b,
        )
    )
    assert unauth_resched["status"] == "UNAUTHORIZED_RECORD_ACCESS"
    assert unauth_resched["code"] == 403

    unauth_cancel = asyncio.run(
        invoke_mcp_tool(
            "cancel_shelter_visit",
            session_auth_token=token2,
            booking_code=code,
            user_confirmed=True,
        )
    )
    assert unauth_cancel["status"] == "UNAUTHORIZED_RECORD_ACCESS"

    # Adopter 1 reschedules to slot_b
    resched = asyncio.run(
        invoke_mcp_tool(
            "reschedule_shelter_visit",
            session_auth_token=token1,
            booking_code=code,
            new_slot_id=slot_b,
        )
    )
    assert resched["status"] == "CONFIRMED"
    assert resched["new_slot_id"] == slot_b

    # Cancel requires user_confirmed=True
    need_conf = asyncio.run(
        invoke_mcp_tool(
            "cancel_shelter_visit",
            session_auth_token=token1,
            booking_code=code,
            user_confirmed=False,
        )
    )
    assert need_conf["status"] == "CONFIRMATION_REQUIRED"

    cancelled = asyncio.run(
        invoke_mcp_tool(
            "cancel_shelter_visit",
            session_auth_token=token1,
            booking_code=code,
            user_confirmed=True,
        )
    )
    assert cancelled["status"] == "CANCELLED"


def test_fault_injection_timeout_and_transfer_fallback(isolated_db):
    update_fault_state(simulate_api_timeout=True, simulate_timeout_seconds=4.5)
    res = asyncio.run(invoke_mcp_tool("check_visit_slots", pet_id=1))
    assert res["status"] == "TIMEOUT"
    assert res["code"] == 504
    update_fault_state(simulate_api_timeout=False)

    # Transfer success vs fallback
    ok = asyncio.run(
        invoke_mcp_tool(
            "handoff_to_human_coordinator",
            session_id="test-s1",
            caller_phone="+919820111001",
            summary="Adopter wants urgent medical update.\nCalled about Bruno.\nNeeds vet callback.",
        )
    )
    assert ok["status"] == "TRANSFERRED"

    update_fault_state(simulate_transfer_failure=True)
    fb = asyncio.run(
        invoke_mcp_tool(
            "handoff_to_human_coordinator",
            session_id="test-s2",
            caller_phone="+919820111001",
            summary="Adopter requested coordinator.\nTransfer line busy.\nQueue priority callback.",
        )
    )
    assert fb["status"] == "CALLBACK_QUEUED"
    assert fb["ticket_id"].startswith("CBK-")


def test_self_improving_pipeline_deploy_and_rollback(isolated_db):
    snapshot = get_kb_snapshot()
    try:
        before = search_kb("international pet travel health certificate and airline export NOC")
        assert before["status"] == "NO_KB_MATCH"

        analyzed = improvement_engine.analyze_failed_calls(min_cluster_size=1, use_llm=False)
        assert analyzed["newly_created"] >= 1
        travel_prop = next(
            p for p in analyzed["proposals"] if "travel" in p["cluster_theme"].lower()
        )
        assert travel_prop["validation_passed"] is True
        assert travel_prop["status"] == "pending_approval"

        deployed = improvement_engine.deploy_proposal(travel_prop["id"])
        assert deployed["status"] == "DEPLOYED"

        after_deploy = search_kb("international pet travel health certificate and airline export NOC")
        assert after_deploy["status"] == "KB_MATCH"

        rolled_back = improvement_engine.rollback_proposal(travel_prop["id"])
        assert rolled_back["status"] == "ROLLED_BACK"

        after_rollback = search_kb("international pet travel health certificate and airline export NOC")
        assert after_rollback["status"] == "NO_KB_MATCH"
    finally:
        restore_kb_snapshot(snapshot)
