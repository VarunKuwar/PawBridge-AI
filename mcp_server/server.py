"""FastMCP server exposing all 9 mandatory PawBridge AI tools with strict 4s timeouts & safety guardrails."""

from __future__ import annotations

import asyncio
from typing import Any, Callable, TypeVar

from fastmcp import FastMCP

from backend import workflows
from backend.config import settings
from backend.database import init_db
from knowledge_base.rag_engine import search_kb

T = TypeVar("T")

mcp = FastMCP("PawBridge Concierge MCP")


async def _exec_with_timeout(fn: Callable[..., T], *args: Any, **kwargs: Any) -> Any:
    """Enforce strict per-tool timeout guard (default 4.0s) so voice turns never hang."""
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(fn, *args, **kwargs),
            timeout=settings.tool_timeout_seconds,
        )
    except asyncio.TimeoutError:
        return {
            "status": "TIMEOUT",
            "code": 504,
            "message": (
                "The shelter database took too long to respond (timeout). "
                "Do NOT confirm any booking or change. Apologize transparently and offer to retry or log a human callback."
            ),
        }


@mcp.tool()
async def search_shelter_kb(query: str) -> dict[str, Any]:
    """
    Search the official PawBridge shelter knowledge base (hours, fees, vaccination/spay-neuter rules,
    home-check requirements, foster policy, emergency contacts).
    Returns status='NO_KB_MATCH' when confidence is below threshold; NEVER hallucinate unsupported policies.
    """
    return await _exec_with_timeout(search_kb, query)


@mcp.tool()
async def search_adoptable_pets(
    species: str | None = None,
    breed: str | None = None,
    size: str | None = None,
    max_age: int | None = None,
    vaccinated_only: bool = False,
) -> dict[str, Any]:
    """Search live adoptable pets in the shelter database by species, breed, size, max age (months), and vaccination status."""
    return await _exec_with_timeout(
        workflows.search_adoptable_pets,
        species=species,
        breed=breed,
        size=size,
        max_age=max_age,
        vaccinated_only=vaccinated_only,
        status="available",
    )


@mcp.tool()
async def verify_adopter_identity(phone: str, pin: str) -> dict[str, Any]:
    """Verify an adopter's registered phone number and 4-digit PIN, issuing a short-lived signed session_auth_token."""
    return await _exec_with_timeout(workflows.verify_adopter_identity, phone=phone, pin=pin)


@mcp.tool()
async def check_visit_slots(pet_id: int | None = None, date: str | None = None) -> dict[str, Any]:
    """Check real-time available meet-and-greet visit slots for a pet and optional YYYY-MM-DD date."""
    return await _exec_with_timeout(workflows.check_visit_slots, pet_id=pet_id, date=date)


@mcp.tool()
async def book_shelter_visit(session_auth_token: str, pet_id: int, slot_id: int) -> dict[str, Any]:
    """
    Deterministically book a shelter visit slot for a verified adopter.
    Only returns status='CONFIRMED' with booking_code after database commit.
    If slot was taken, returns status='SLOT_UNAVAILABLE' with alternative slots.
    """
    return await _exec_with_timeout(
        workflows.book_shelter_visit,
        session_auth_token=session_auth_token,
        pet_id=pet_id,
        slot_id=slot_id,
    )


@mcp.tool()
async def reschedule_shelter_visit(
    session_auth_token: str, booking_code: str, new_slot_id: int
) -> dict[str, Any]:
    """Reschedule an existing confirmed shelter visit after verifying adopter record ownership."""
    return await _exec_with_timeout(
        workflows.reschedule_shelter_visit,
        session_auth_token=session_auth_token,
        booking_code=booking_code,
        new_slot_id=new_slot_id,
    )


@mcp.tool()
async def cancel_shelter_visit(
    session_auth_token: str, booking_code: str, user_confirmed: bool = False
) -> dict[str, Any]:
    """
    Cancel a confirmed shelter visit. Requires explicit verbal confirmation (user_confirmed=True)
    and verifies adopter record ownership in the backend.
    """
    return await _exec_with_timeout(
        workflows.cancel_shelter_visit,
        session_auth_token=session_auth_token,
        booking_code=booking_code,
        user_confirmed=user_confirmed,
    )


@mcp.tool()
async def get_application_status(session_auth_token: str) -> dict[str, Any]:
    """Return ONLY the verified adopter's own adoption applications and visit appointments."""
    return await _exec_with_timeout(
        workflows.get_application_status,
        session_auth_token=session_auth_token,
    )


@mcp.tool()
async def handoff_to_human_coordinator(
    session_id: str,
    caller_phone: str,
    summary: str,
    urgency: str = "normal",
) -> dict[str, Any]:
    """
    Transfer the caller to a human adoption coordinator with a concise 3-bullet summary.
    If transfer fails or coordinator is unavailable, logs a priority callback ticket in escalations.
    """
    return await _exec_with_timeout(
        workflows.handoff_to_human_coordinator,
        session_id=session_id,
        caller_phone=caller_phone,
        summary=summary,
        urgency=urgency,
    )


TOOL_REGISTRY: dict[str, Callable[..., Any]] = {
    "search_shelter_kb": search_shelter_kb.fn if hasattr(search_shelter_kb, "fn") else search_shelter_kb,
    "search_adoptable_pets": search_adoptable_pets.fn if hasattr(search_adoptable_pets, "fn") else search_adoptable_pets,
    "verify_adopter_identity": verify_adopter_identity.fn if hasattr(verify_adopter_identity, "fn") else verify_adopter_identity,
    "check_visit_slots": check_visit_slots.fn if hasattr(check_visit_slots, "fn") else check_visit_slots,
    "book_shelter_visit": book_shelter_visit.fn if hasattr(book_shelter_visit, "fn") else book_shelter_visit,
    "reschedule_shelter_visit": reschedule_shelter_visit.fn if hasattr(reschedule_shelter_visit, "fn") else reschedule_shelter_visit,
    "cancel_shelter_visit": cancel_shelter_visit.fn if hasattr(cancel_shelter_visit, "fn") else cancel_shelter_visit,
    "get_application_status": get_application_status.fn if hasattr(get_application_status, "fn") else get_application_status,
    "handoff_to_human_coordinator": handoff_to_human_coordinator.fn if hasattr(handoff_to_human_coordinator, "fn") else handoff_to_human_coordinator,
}


async def invoke_mcp_tool(tool_name: str, **kwargs: Any) -> dict[str, Any]:
    """Invoke a registered FastMCP tool in-process or via FastMCP Client."""
    if tool_name not in TOOL_REGISTRY:
        return {"status": "UNKNOWN_TOOL", "message": f"Tool {tool_name} is not registered."}
    fn = TOOL_REGISTRY[tool_name]
    if asyncio.iscoroutinefunction(fn):
        return await fn(**kwargs)
    return await asyncio.to_thread(fn, **kwargs)


if __name__ == "__main__":
    init_db()
    mcp.run()
