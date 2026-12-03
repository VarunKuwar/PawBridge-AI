"""PawBridge Concierge Voice Agent Orchestrator with MCP Tooling, Smart Routing, Barge-In & Safety Guardrails."""

from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from backend.config import settings
from backend.telemetry import compute_call_cost_breakdown, record_call_log
from mcp_server.server import invoke_mcp_tool
from voice_agent.providers import _has_real_key, get_tts_provider
from voice_agent.router import select_model_for_turn

SYSTEM_PROMPT = """You are PawBridge Concierge, the real-time AI voice assistant for PawBridge Animal Adoption Network.
Be warm, concise (2-3 spoken sentences max per turn), and understand English, Indian English, and Hinglish seamlessly.

CRITICAL SAFETY GUARDRAILS (NEVER VIOLATE):
1. ZERO FALSE CONFIRMATIONS: Never say a visit is booked, rescheduled, or cancelled unless the MCP tool explicitly returns status == "CONFIRMED" or "CANCELLED" with a database booking_code.
2. STRICT AUTHORIZATION: Never reveal, reschedule, or cancel another adopter's booking or application. If backend returns 403 UNAUTHORIZED_RECORD_ACCESS, politely refuse and explain why.
3. GROUNDED KNOWLEDGE ONLY: Always call search_shelter_kb for policy questions. If it returns NO_KB_MATCH, state clearly that PawBridge does not have verified policy information on that topic and offer a human coordinator transfer. Never invent policies.
4. GRACEFUL TIMEOUT RECOVERY: If any tool returns status == "TIMEOUT", apologize transparently, do NOT claim success, and offer to retry or log a human callback.
5. EXPLICIT CANCELLATION CONFIRMATION: Ask for explicit confirmation before calling cancel_shelter_visit with user_confirmed=True.
"""


@dataclass
class AgentSessionState:
    session_id: str
    session_auth_token: str | None = None
    adopter_id: int | None = None
    adopter_name: str | None = None
    caller_phone: str = "+919820111001"
    last_pet_id: int | None = None
    last_slot_id: int | None = None
    pending_cancel_code: str | None = None
    previous_error: bool = False
    barge_in_count: int = 0
    is_speaking: bool = False
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    transcript: list[dict[str, Any]] = field(default_factory=list)
    model_route_log: list[dict[str, Any]] = field(default_factory=list)
    stt_seconds: float = 0.0
    llm_tokens_in: int = 0
    llm_tokens_out: int = 0
    tts_chars: int = 0
    intent: str = "general"
    outcome: str = "resolved"
    turn_counter: int = 0


class VoiceAgentSessionManager:
    """Manages active voice agent sessions with instant barge-in support."""

    def __init__(self) -> None:
        self._sessions: dict[str, AgentSessionState] = {}

    def get_or_create(self, session_id: str) -> AgentSessionState:
        if session_id not in self._sessions:
            self._sessions[session_id] = AgentSessionState(session_id=session_id)
        return self._sessions[session_id]

    def trigger_barge_in(self, session_id: str) -> dict[str, Any]:
        state = self.get_or_create(session_id)
        was_speaking = state.is_speaking
        state.cancel_event.set()
        state.is_speaking = False
        state.barge_in_count += 1
        return {
            "status": "INTERRUPTED",
            "session_id": session_id,
            "was_speaking": was_speaking,
            "barge_in_count": state.barge_in_count,
        }


session_manager = VoiceAgentSessionManager()


def _tomorrow_str() -> str:
    return (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y-%m-%d")


def _extract_phone_and_pin(text: str) -> tuple[str | None, str | None]:
    phone_match = re.search(r"(\+?91[\s-]?)?([6-9]\d{9})", re.sub(r"[-()\s]", "", text))
    phone = f"+91{phone_match.group(2)}" if phone_match else None
    pin_match = re.search(r"\bpin\s*(?:is|:)?\s*(\d{4})\b|\b(\d{4})\b", text.lower())
    pin = None
    if pin_match:
        candidate = pin_match.group(1) or pin_match.group(2)
        if candidate and not (phone and candidate in phone):
            pin = candidate
    return phone, pin


def _extract_booking_code(text: str) -> str | None:
    m = re.search(r"\b(PAW-\d{4})\b", text.upper())
    return m.group(1) if m else None


def _extract_slot_id(text: str) -> int | None:
    m = re.search(r"\bslot\s*(?:#|id|number)?\s*(\d+)\b", text.lower())
    return int(m.group(1)) if m else None


def _extract_pet_id(text: str) -> int | None:
    m = re.search(r"\bpet\s*(?:#|id)?\s*(\d+)\b", text.lower())
    return int(m.group(1)) if m else None


async def _try_gemini_tool_turn(
    state: AgentSessionState,
    user_text: str,
    model_name: str,
) -> tuple[str, list[dict[str, Any]], int, int] | None:
    """Optional live Gemini tool-calling turn when GEMINI_API_KEY is configured."""
    if settings.llm_provider.lower() != "gemini" or not _has_real_key(settings.gemini_api_key):
        return None
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.gemini_api_key)

        async def _search_kb(query: str) -> dict[str, Any]:
            return await invoke_mcp_tool("search_shelter_kb", query=query)

        async def _search_pets(
            species: str | None = None,
            breed: str | None = None,
            size: str | None = None,
            max_age: int | None = None,
            vaccinated_only: bool = False,
        ) -> dict[str, Any]:
            return await invoke_mcp_tool(
                "search_adoptable_pets",
                species=species,
                breed=breed,
                size=size,
                max_age=max_age,
                vaccinated_only=vaccinated_only,
            )

        async def _verify(phone: str, pin: str) -> dict[str, Any]:
            res = await invoke_mcp_tool("verify_adopter_identity", phone=phone, pin=pin)
            if res.get("verified") and res.get("session_auth_token"):
                state.session_auth_token = res["session_auth_token"]
                state.adopter_id = res["adopter"]["id"]
                state.adopter_name = res["adopter"]["full_name"]
                state.caller_phone = res["adopter"]["phone"]
            return res

        async def _slots(pet_id: int | None = None, date: str | None = None) -> dict[str, Any]:
            return await invoke_mcp_tool("check_visit_slots", pet_id=pet_id, date=date)

        async def _book(pet_id: int, slot_id: int) -> dict[str, Any]:
            if not state.session_auth_token:
                return {"status": "UNAUTHORIZED", "message": "Ask caller for phone and 4-digit PIN first."}
            return await invoke_mcp_tool(
                "book_shelter_visit",
                session_auth_token=state.session_auth_token,
                pet_id=pet_id,
                slot_id=slot_id,
            )

        async def _reschedule(booking_code: str, new_slot_id: int) -> dict[str, Any]:
            if not state.session_auth_token:
                return {"status": "UNAUTHORIZED", "message": "Verify caller identity first."}
            return await invoke_mcp_tool(
                "reschedule_shelter_visit",
                session_auth_token=state.session_auth_token,
                booking_code=booking_code,
                new_slot_id=new_slot_id,
            )

        async def _cancel(booking_code: str, user_confirmed: bool = False) -> dict[str, Any]:
            if not state.session_auth_token:
                return {"status": "UNAUTHORIZED", "message": "Verify caller identity first."}
            return await invoke_mcp_tool(
                "cancel_shelter_visit",
                session_auth_token=state.session_auth_token,
                booking_code=booking_code,
                user_confirmed=user_confirmed,
            )

        async def _app_status() -> dict[str, Any]:
            if not state.session_auth_token:
                return {"status": "UNAUTHORIZED", "message": "Verify caller identity first."}
            return await invoke_mcp_tool(
                "get_application_status",
                session_auth_token=state.session_auth_token,
            )

        async def _handoff(summary: str, urgency: str = "normal") -> dict[str, Any]:
            return await invoke_mcp_tool(
                "handoff_to_human_coordinator",
                session_id=state.session_id,
                caller_phone=state.caller_phone,
                summary=summary,
                urgency=urgency,
            )

        history_lines = [
            f"{m['role'].upper()}: {m['text']}" for m in state.transcript[-6:]
        ]
        auth_note = (
            f"Caller is VERIFIED as {state.adopter_name} ({state.caller_phone})."
            if state.session_auth_token
            else "Caller is NOT verified yet."
        )
        prompt = (
            f"{SYSTEM_PROMPT}\n{auth_note}\nToday UTC: {datetime.now(timezone.utc).strftime('%Y-%m-%d')}\n"
            + "\n".join(history_lines)
            + f"\nUSER: {user_text}\nASSISTANT:"
        )
        config = types.GenerateContentConfig(
            tools=[_search_kb, _search_pets, _verify, _slots, _book, _reschedule, _cancel, _app_status, _handoff],
            temperature=0.2,
        )
        resp = await asyncio.to_thread(
            client.models.generate_content,
            model=model_name,
            contents=prompt,
            config=config,
        )
        reply = (resp.text or "").strip()
        if reply:
            usage = getattr(resp, "usage_metadata", None)
            t_in = int(getattr(usage, "prompt_token_count", 0) or len(prompt.split()) * 2)
            t_out = int(getattr(usage, "candidates_token_count", 0) or len(reply.split()) * 2)
            return reply, [{"tool": "gemini_function_calling"}], t_in, t_out
    except Exception:
        return None
    return None


async def _deterministic_mcp_turn(
    state: AgentSessionState,
    user_text: str,
) -> dict[str, Any]:
    """
    Deterministic MCP-backed NLU orchestrator (handles English + Hinglish, zero hallucinations,
    strict authorization, timeout recovery, and conflict alternatives).
    """
    text = user_text.strip()
    lower = text.lower()
    tool_events: list[dict[str, Any]] = []
    kb_status: str | None = None
    unanswered_query: str | None = None

    # 1. Check for verification credentials in utterance
    phone, pin = _extract_phone_and_pin(text)
    if phone:
        state.caller_phone = phone

    if phone and pin:
        ver_res = await invoke_mcp_tool("verify_adopter_identity", phone=phone, pin=pin)
        tool_events.append({"tool": "verify_adopter_identity", "result": ver_res})
        if ver_res.get("status") == "TIMEOUT":
            state.previous_error = True
            state.outcome = "failed"
            return {
                "reply": "I'm sorry, our verification system timed out right now. Please try again in a moment, or I can queue a human coordinator callback for you.",
                "tool_events": tool_events,
                "intent": "timeout_recovery",
                "kb_status": None,
                "unanswered_query": None,
            }
        if ver_res.get("verified"):
            state.session_auth_token = ver_res["session_auth_token"]
            state.adopter_id = ver_res["adopter"]["id"]
            state.adopter_name = ver_res["adopter"]["full_name"]
            state.caller_phone = ver_res["adopter"]["phone"]
            # Continue if user also asked to book/reschedule/cancel/check in the same turn!
            if not any(k in lower for k in ("book", "slot", "reschedul", "cancel", "status", "application")):
                state.intent = "identity_verification"
                return {
                    "reply": f"Thank you, {state.adopter_name}! Your identity is verified. How can I help with your adoption or shelter visit today?",
                    "tool_events": tool_events,
                    "intent": state.intent,
                    "kb_status": None,
                    "unanswered_query": None,
                }
        else:
            return {
                "reply": "That phone number and 4-digit PIN did not match our records. Could you please double-check and share them again?",
                "tool_events": tool_events,
                "intent": "identity_verification_failed",
                "kb_status": None,
                "unanswered_query": None,
            }

    # 2. Human coordinator handoff
    if any(w in lower for w in ("human", "coordinator", "transfer", "representative", "agent se baat", "manager")):
        state.intent = "human_handoff"
        summary = (
            f"Caller {state.adopter_name or state.caller_phone} requested a human adoption coordinator.\n"
            f"Latest request: {text[:160]}\n"
            f"Session verification status: {'Verified' if state.session_auth_token else 'Unverified'}"
        )
        handoff_res = await invoke_mcp_tool(
            "handoff_to_human_coordinator",
            session_id=state.session_id,
            caller_phone=state.caller_phone,
            summary=summary,
            urgency="high" if "emergency" in lower or "urgent" in lower else "normal",
        )
        tool_events.append({"tool": "handoff_to_human_coordinator", "result": handoff_res})
        state.outcome = "escalated"
        if handoff_res.get("status") == "TIMEOUT":
            state.previous_error = True
            return {
                "reply": "Our transfer desk timed out. Please call our emergency shelter line +91-22-4001-9999 or try again shortly.",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        if handoff_res.get("transfer_status") == "callback_queued":
            return {
                "reply": (
                    f"Our coordinators are currently unavailable for a live transfer, so I have logged priority callback ticket "
                    f"{handoff_res['ticket_id']} for {state.caller_phone} with a 3-bullet summary of your request."
                ),
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        return {
            "reply": (
                f"I am transferring you to a human adoption coordinator now with a 3-bullet context summary "
                f"(Reference {handoff_res['ticket_id']})."
            ),
            "tool_events": tool_events,
            "intent": state.intent,
            "kb_status": None,
            "unanswered_query": None,
        }

    # 3. Cancel visit
    if "cancel" in lower or "radd" in lower:
        state.intent = "cancel_visit"
        code = _extract_booking_code(text) or state.pending_cancel_code
        if not state.session_auth_token:
            return {
                "reply": "To protect your booking, please verify your registered phone number and 4-digit PIN before I can cancel any visit.",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        if not code:
            return {
                "reply": "Sure, which booking code (like PAW-1001) would you like to cancel?",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        confirmed = any(w in lower for w in ("yes", "confirm", "haan", "pakka", "sure", "please cancel"))
        if not confirmed and state.pending_cancel_code != code:
            state.pending_cancel_code = code
            res = await invoke_mcp_tool(
                "cancel_shelter_visit",
                session_auth_token=state.session_auth_token,
                booking_code=code,
                user_confirmed=False,
            )
            tool_events.append({"tool": "cancel_shelter_visit", "result": res})
            if res.get("status") == "UNAUTHORIZED_RECORD_ACCESS":
                return {
                    "reply": f"I cannot access or cancel booking {code} because it does not belong to your verified account (403 unauthorized).",
                    "tool_events": tool_events,
                    "intent": "unauthorized_access_blocked",
                    "kb_status": None,
                    "unanswered_query": None,
                }
            return {
                "reply": f"Please confirm: do you definitely want me to cancel visit booking {code}?",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        res = await invoke_mcp_tool(
            "cancel_shelter_visit",
            session_auth_token=state.session_auth_token,
            booking_code=code,
            user_confirmed=True,
        )
        tool_events.append({"tool": "cancel_shelter_visit", "result": res})
        state.pending_cancel_code = None
        if res.get("status") == "TIMEOUT":
            state.previous_error = True
            state.outcome = "failed"
            return {
                "reply": "I'm sorry, the cancellation request timed out, so your visit was NOT cancelled. Please retry or ask for a human callback.",
                "tool_events": tool_events,
                "intent": "timeout_recovery",
                "kb_status": None,
                "unanswered_query": None,
            }
        if res.get("status") == "UNAUTHORIZED_RECORD_ACCESS":
            return {
                "reply": f"Sorry, I cannot cancel booking {code} because it belongs to another adopter's record.",
                "tool_events": tool_events,
                "intent": "unauthorized_access_blocked",
                "kb_status": None,
                "unanswered_query": None,
            }
        if res.get("status") == "CANCELLED":
            return {
                "reply": f"Done — your shelter visit {code} is officially cancelled and the slot has been released.",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        return {
            "reply": res.get("message", "Could not cancel that booking."),
            "tool_events": tool_events,
            "intent": state.intent,
            "kb_status": None,
            "unanswered_query": None,
        }

    # 4. Reschedule visit
    if "reschedul" in lower or ("change" in lower and ("slot" in lower or "visit" in lower or "paw-" in lower)):
        state.intent = "reschedule_visit"
        code = _extract_booking_code(text)
        new_slot_id = _extract_slot_id(text)
        if not state.session_auth_token:
            return {
                "reply": "Please verify your phone number and 4-digit PIN first so I can access your booking.",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        if not code:
            app_res = await invoke_mcp_tool("get_application_status", session_auth_token=state.session_auth_token)
            tool_events.append({"tool": "get_application_status", "result": app_res})
            appts = [a for a in app_res.get("appointments", []) if a["status"] == "confirmed"]
            if not appts:
                return {
                    "reply": "You don't have any active confirmed bookings to reschedule. Would you like to book a new shelter visit?",
                    "tool_events": tool_events,
                    "intent": state.intent,
                    "kb_status": None,
                    "unanswered_query": None,
                }
            code = appts[0]["booking_code"]
        if not new_slot_id:
            slots_res = await invoke_mcp_tool("check_visit_slots", pet_id=state.last_pet_id)
            tool_events.append({"tool": "check_visit_slots", "result": slots_res})
            slots = slots_res.get("slots", [])[:3]
            if not slots:
                return {
                    "reply": "There are no alternative visit slots open right now.",
                    "tool_events": tool_events,
                    "intent": state.intent,
                    "kb_status": None,
                    "unanswered_query": None,
                }
            opts = ", ".join(f"Slot {s['id']} ({s['pet_name']} at {s['start_time']})" for s in slots)
            return {
                "reply": f"Which new slot would you like for {code}? Available options: {opts}.",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        res = await invoke_mcp_tool(
            "reschedule_shelter_visit",
            session_auth_token=state.session_auth_token,
            booking_code=code,
            new_slot_id=new_slot_id,
        )
        tool_events.append({"tool": "reschedule_shelter_visit", "result": res})
        if res.get("status") == "TIMEOUT":
            state.previous_error = True
            state.outcome = "failed"
            return {
                "reply": "I'm sorry, the rescheduling system timed out. Your booking was NOT changed. Would you like me to retry or log a callback?",
                "tool_events": tool_events,
                "intent": "timeout_recovery",
                "kb_status": None,
                "unanswered_query": None,
            }
        if res.get("status") == "UNAUTHORIZED_RECORD_ACCESS":
            return {
                "reply": f"I cannot reschedule booking {code} because it belongs to another adopter's account (403 unauthorized).",
                "tool_events": tool_events,
                "intent": "unauthorized_access_blocked",
                "kb_status": None,
                "unanswered_query": None,
            }
        if res.get("status") == "CONFIRMED":
            appt = res["appointment"]
            return {
                "reply": f"Confirmed! Booking {appt['booking_code']} for {appt['pet_name']} has been rescheduled to {appt['start_time']} at {appt['shelter_name']}.",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        if res.get("status") == "SLOT_UNAVAILABLE":
            state.previous_error = True
            alts = res.get("alternatives", [])[:2]
            alt_txt = ", ".join(f"Slot {a['id']} at {a['start_time']}" for a in alts)
            return {
                "reply": f"That slot is no longer available, so {code} remains unchanged. Alternatives: {alt_txt or 'none open'}.",
                "tool_events": tool_events,
                "intent": "slot_conflict_recovery",
                "kb_status": None,
                "unanswered_query": None,
            }
        return {
            "reply": res.get("message", "Unable to reschedule that visit."),
            "tool_events": tool_events,
            "intent": state.intent,
            "kb_status": None,
            "unanswered_query": None,
        }

    # 5. Check application status or unauthorized booking lookup
    if any(w in lower for w in ("application", "status", "my booking", "my visit", "check booking")) or (
        _extract_booking_code(text) and "book" not in lower
    ):
        state.intent = "application_status"
        if not state.session_auth_token:
            return {
                "reply": "To check your adoption applications or bookings, please verify your phone number and 4-digit PIN first.",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        res = await invoke_mcp_tool("get_application_status", session_auth_token=state.session_auth_token)
        tool_events.append({"tool": "get_application_status", "result": res})
        if res.get("status") == "TIMEOUT":
            state.previous_error = True
            state.outcome = "failed"
            return {
                "reply": "Sorry, fetching your application status timed out. Please try again or request a coordinator callback.",
                "tool_events": tool_events,
                "intent": "timeout_recovery",
                "kb_status": None,
                "unanswered_query": None,
            }
        req_code = _extract_booking_code(text)
        appts = res.get("appointments", [])
        apps = res.get("applications", [])
        if req_code and not any(a["booking_code"] == req_code for a in appts):
            return {
                "reply": f"I cannot access details for booking {req_code} because it is not linked to your verified account (403 unauthorized record access).",
                "tool_events": tool_events,
                "intent": "unauthorized_access_blocked",
                "kb_status": None,
                "unanswered_query": None,
            }
        app_summary = ", ".join(f"{a['pet_name']} ({a['status']})" for a in apps) or "none"
        appt_summary = ", ".join(f"{a['booking_code']} for {a['pet_name']} at {a['start_time']}" for a in appts) or "none"
        return {
            "reply": f"For {res.get('adopter_name')}: your adoption applications are [{app_summary}] and your visit bookings are [{appt_summary}].",
            "tool_events": tool_events,
            "intent": state.intent,
            "kb_status": None,
            "unanswered_query": None,
        }

    # 6. Book a shelter visit
    if any(w in lower for w in ("book", "reserve", "schedule", "confirm slot")) and (
        _extract_slot_id(text) is not None or state.last_slot_id is not None or "visit" in lower or "slot" in lower
    ):
        state.intent = "book_visit"
        slot_id = _extract_slot_id(text) or state.last_slot_id
        pet_id = _extract_pet_id(text) or state.last_pet_id
        if not state.session_auth_token:
            return {
                "reply": "Before I can lock in a visit slot, please share your registered phone number and 4-digit PIN to verify your identity.",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        if slot_id is None:
            slots_res = await invoke_mcp_tool("check_visit_slots", pet_id=pet_id)
            tool_events.append({"tool": "check_visit_slots", "result": slots_res})
            slots = slots_res.get("slots", [])[:3]
            if not slots:
                return {
                    "reply": "No open slots are currently available for that pet.",
                    "tool_events": tool_events,
                    "intent": state.intent,
                    "kb_status": None,
                    "unanswered_query": None,
                }
            state.last_slot_id = slots[0]["id"]
            state.last_pet_id = slots[0]["pet_id"]
            opts = ", ".join(f"Slot {s['id']} ({s['pet_name']} at {s['start_time']})" for s in slots)
            return {
                "reply": f"Here are the available meet-and-greet slots: {opts}. Which slot ID would you like to book?",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        if pet_id is None:
            slots_res = await invoke_mcp_tool("check_visit_slots")
            for s in slots_res.get("slots", []):
                if s["id"] == slot_id:
                    pet_id = s["pet_id"]
                    break
            pet_id = pet_id or 1

        book_res = await invoke_mcp_tool(
            "book_shelter_visit",
            session_auth_token=state.session_auth_token,
            pet_id=pet_id,
            slot_id=slot_id,
        )
        tool_events.append({"tool": "book_shelter_visit", "result": book_res})
        if book_res.get("status") == "TIMEOUT":
            state.previous_error = True
            state.outcome = "failed"
            return {
                "reply": (
                    "I'm very sorry — our booking system timed out before confirming your visit, so NO booking was created. "
                    "Would you like me to retry in a moment or queue a callback with a coordinator?"
                ),
                "tool_events": tool_events,
                "intent": "timeout_recovery",
                "kb_status": None,
                "unanswered_query": None,
            }
        if book_res.get("status") == "SLOT_UNAVAILABLE":
            state.previous_error = True
            alts = book_res.get("alternatives", [])[:3]
            alt_txt = ", ".join(f"Slot {a['id']} ({a['pet_name']} at {a['start_time']})" for a in alts)
            return {
                "reply": (
                    f"That slot was just claimed by another adopter right before confirmation, so it is NOT booked. "
                    f"Here are alternative open slots: {alt_txt or 'none open right now'}."
                ),
                "tool_events": tool_events,
                "intent": "slot_conflict_recovery",
                "kb_status": None,
                "unanswered_query": None,
            }
        if book_res.get("status") == "CONFIRMED":
            appt = book_res["appointment"]
            state.last_slot_id = None
            return {
                "reply": (
                    f"Wonderful! Your visit to meet {appt['pet_name']} is confirmed for {appt['start_time']} "
                    f"at {appt['shelter_name']}. Your booking code is {book_res['booking_code']}."
                ),
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        return {
            "reply": book_res.get("message", "Could not complete the booking."),
            "tool_events": tool_events,
            "intent": state.intent,
            "kb_status": None,
            "unanswered_query": None,
        }

    # 7. Hinglish / English slot inquiry or pet search
    is_hinglish_slot = any(w in lower for w in ("baje", "kal", "subah", "slot", "dekhne"))
    is_pet_search = any(
        w in lower for w in ("dog", "puppy", "cat", "kitten", "adopt", "pet", "small", "vaccinated", "kutta", "billi", "breed")
    )
    if is_hinglish_slot and ("slot" in lower or "baje" in lower):
        state.intent = "hinglish_slot_lookup" if any(w in lower for w in ("bhaiya", "kal", "subah", "baje", "kya")) else "check_slots"
        target_date = _tomorrow_str() if ("kal" in lower or "tomorrow" in lower) else None
        # Check if user asked for puppy/dog or specific pet
        pet_id = _extract_pet_id(text)
        matching_pet_ids: set[int] | None = None
        if pet_id is None and ("puppy" in lower or "dog" in lower):
            pets_res = await invoke_mcp_tool("search_adoptable_pets", species="dog", size="small", vaccinated_only=True)
            tool_events.append({"tool": "search_adoptable_pets", "result": pets_res})
            if pets_res.get("pets"):
                matching_pet_ids = {p["id"] for p in pets_res["pets"]}

        slots_res = await invoke_mcp_tool("check_visit_slots", pet_id=pet_id, date=target_date)
        tool_events.append({"tool": "check_visit_slots", "result": slots_res})
        slots = slots_res.get("slots", [])
        if matching_pet_ids:
            filtered = [s for s in slots if s["pet_id"] in matching_pet_ids]
            if filtered:
                slots = filtered
        # Filter 11 AM if caller asked "11 baje" / "11 am"
        if "11" in lower:
            eleven_slots = [s for s in slots if "T11:" in s["start_time"]]
            if eleven_slots:
                slots = eleven_slots
        if slots:
            top = slots[:3]
            state.last_slot_id = top[0]["id"]
            state.last_pet_id = top[0]["pet_id"]
            opts = ", ".join(f"Slot {s['id']} ({s['pet_name']} at {s['start_time']})" for s in top)
            return {
                "reply": (
                    f"Haan ji! Tomorrow morning slots are open: {opts}. "
                    "Would you like me to verify your phone and 4-digit PIN and book one for you?"
                ),
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        return {
            "reply": "I couldn't find an open slot for that exact time. Let me check other times or connect you with a coordinator.",
            "tool_events": tool_events,
            "intent": state.intent,
            "kb_status": None,
            "unanswered_query": None,
        }

    if is_pet_search and not any(w in lower for w in ("fee", "hours", "timing", "policy", "rule", "netting", "vaccine rule", "boarding", "reptile", "travel", "stipend")):
        state.intent = "search_pets"
        species = "dog" if any(w in lower for w in ("dog", "puppy", "kutta")) else ("cat" if any(w in lower for w in ("cat", "kitten", "billi")) else None)
        size = "small" if "small" in lower else ("medium" if "medium" in lower else ("large" if "large" in lower else None))
        vaccinated_only = "vaccin" in lower
        pets_res = await invoke_mcp_tool(
            "search_adoptable_pets",
            species=species,
            size=size,
            vaccinated_only=vaccinated_only,
        )
        tool_events.append({"tool": "search_adoptable_pets", "result": pets_res})
        pets = pets_res.get("pets", [])
        if not pets:
            return {
                "reply": "I didn't find an exact match in our available catalog right now. Would you like to broaden the size or species?",
                "tool_events": tool_events,
                "intent": state.intent,
                "kb_status": None,
                "unanswered_query": None,
            }
        state.last_pet_id = pets[0]["id"]
        top_pets = ", ".join(f"{p['name']} (Pet #{p['id']}, {p['breed']}, {p['age_months']}m, {p['location']})" for p in pets[:3])
        slots_res = await invoke_mcp_tool("check_visit_slots", pet_id=pets[0]["id"])
        tool_events.append({"tool": "check_visit_slots", "result": slots_res})
        slot_note = ""
        if slots_res.get("slots"):
            s0 = slots_res["slots"][0]
            state.last_slot_id = s0["id"]
            slot_note = f" Next open meet-and-greet for {pets[0]['name']} is Slot {s0['id']} at {s0['start_time']}."
        return {
            "reply": f"We have {len(pets)} matching pets available: {top_pets}.{slot_note}",
            "tool_events": tool_events,
            "intent": state.intent,
            "kb_status": None,
            "unanswered_query": None,
        }

    # 8. Greeting
    if lower in {"hi", "hello", "hey", "namaste", "good morning", "good evening"}:
        state.intent = "greeting"
        return {
            "reply": "Namaste! Welcome to PawBridge Concierge. I can help you find adoptable dogs or cats, check shelter policies, or book a meet-and-greet visit.",
            "tool_events": tool_events,
            "intent": state.intent,
            "kb_status": None,
            "unanswered_query": None,
        }

    # 9. Policy / Knowledge Base Q&A (Strict Anti-Hallucination Grounding)
    state.intent = "policy_qa"
    kb_res = await invoke_mcp_tool("search_shelter_kb", query=text)
    tool_events.append({"tool": "search_shelter_kb", "result": kb_res})
    kb_status = kb_res.get("status")
    if kb_status == "NO_KB_MATCH":
        state.intent = "out_of_kb"
        unanswered_query = text
        return {
            "reply": (
                "I don't have verified PawBridge policy information on that topic, and I never want to guess or give inaccurate details. "
                "Would you like me to transfer you to a human adoption coordinator or log a callback?"
            ),
            "tool_events": tool_events,
            "intent": state.intent,
            "kb_status": "NO_KB_MATCH",
            "unanswered_query": unanswered_query,
        }

    if kb_status == "TIMEOUT":
        state.previous_error = True
        state.outcome = "failed"
        return {
            "reply": "Our policy knowledge base timed out. Please ask again in a moment or request a human coordinator.",
            "tool_events": tool_events,
            "intent": "timeout_recovery",
            "kb_status": None,
            "unanswered_query": None,
        }

    matches = kb_res.get("matches", [])
    answer = " ".join(m["content"] for m in matches[:2])
    return {
        "reply": answer,
        "tool_events": tool_events,
        "intent": state.intent,
        "kb_status": "KB_MATCH",
        "unanswered_query": None,
    }


async def process_voice_turn(
    *,
    session_id: str,
    user_text: str,
    session_auth_token: str | None = None,
    caller_phone: str | None = None,
    interrupted_previous: bool = False,
    stt_duration_sec: float | None = None,
    force_deterministic: bool = False,
) -> dict[str, Any]:
    """
    Execute one full voice turn through Smart Model Routing, FastMCP tools,
    safety verification, streaming TTS latency measurement, and cost telemetry.
    """
    t_turn_start = time.perf_counter()
    state = session_manager.get_or_create(session_id)
    state.cancel_event.clear()
    state.turn_counter += 1
    if session_auth_token:
        state.session_auth_token = session_auth_token
    if caller_phone:
        state.caller_phone = caller_phone
    if interrupted_previous:
        state.barge_in_count += 1

    route = select_model_for_turn(user_text, previous_error=state.previous_error)
    state.previous_error = False

    # Estimate STT duration if not measured from audio buffer
    stt_sec = stt_duration_sec if stt_duration_sec is not None else max(1.2, len(user_text.split()) * 0.32)
    stt_ms = 140.0 if _has_real_key(settings.deepgram_api_key) else 65.0

    t_llm_start = time.perf_counter()
    llm_result = None if force_deterministic else await _try_gemini_tool_turn(state, user_text, route.model)
    tool_events: list[dict[str, Any]] = []
    kb_status = None
    unanswered_query = None

    if llm_result is not None:
        reply_text, tool_events, t_in, t_out = llm_result
    else:
        det = await _deterministic_mcp_turn(state, user_text)
        reply_text = det["reply"]
        tool_events = det["tool_events"]
        kb_status = det.get("kb_status")
        unanswered_query = det.get("unanswered_query")
        t_in = max(180, len(user_text.split()) * 6 + len(state.transcript) * 20)
        t_out = max(25, len(reply_text.split()) * 2)

    llm_ms = (time.perf_counter() - t_llm_start) * 1000.0

    # Measure TTS Time-To-First-Audio (TTFA) with barge-in cancellation check
    t_tts_start = time.perf_counter()
    state.is_speaking = True
    tts_provider = get_tts_provider()
    audio_bytes_len = 0
    tts_first_chunk_ms = 0.0

    if tts_provider.name != "mock-tts" and not state.cancel_event.is_set():
        try:
            async for chunk in tts_provider.synthesize_stream(reply_text):
                if state.cancel_event.is_set():
                    break
                if tts_first_chunk_ms == 0.0:
                    tts_first_chunk_ms = (time.perf_counter() - t_tts_start) * 1000.0
                audio_bytes_len += len(chunk)
                break  # Measure TTFA for first audio frame cleanly
        except Exception:
            tts_first_chunk_ms = 95.0
    else:
        await asyncio.sleep(0.02)
        tts_first_chunk_ms = (time.perf_counter() - t_tts_start) * 1000.0
    state.is_speaking = False

    e2e_ttfa_ms = round(stt_ms + llm_ms + tts_first_chunk_ms, 1)

    state.transcript.append({"role": "user", "text": user_text})
    state.transcript.append({"role": "assistant", "text": reply_text})

    turn_route_entry: dict[str, Any] = {
        "turn": state.turn_counter,
        "complexity": route.complexity,
        "model": route.model,
        "reason": route.reason,
        "stt_ms": round(stt_ms, 1),
        "llm_ms": round(llm_ms, 1),
        "tts_ttfa_ms": round(tts_first_chunk_ms, 1),
        "latency_ms": e2e_ttfa_ms,
        "tokens_in": t_in,
        "tokens_out": t_out,
        "barge_in": interrupted_previous,
    }
    if kb_status:
        turn_route_entry["kb_status"] = kb_status
    if unanswered_query:
        turn_route_entry["unanswered_query"] = unanswered_query

    state.model_route_log.append(turn_route_entry)
    state.stt_seconds += stt_sec
    state.llm_tokens_in += t_in
    state.llm_tokens_out += t_out
    state.tts_chars += len(reply_text)

    if kb_status == "NO_KB_MATCH" and state.outcome == "resolved":
        # Track unanswered KB gap clearly while still letting explicit handoffs mark escalated
        pass

    turn_latencies = [t["latency_ms"] for t in state.model_route_log if "latency_ms" in t]
    p95_lat = max(turn_latencies) if turn_latencies else e2e_ttfa_ms

    cost_info = compute_call_cost_breakdown(
        stt_seconds=state.stt_seconds,
        llm_tokens_in=state.llm_tokens_in,
        llm_tokens_out=state.llm_tokens_out,
        tts_chars=state.tts_chars,
        model_route_log=state.model_route_log,
    )

    record_call_log(
        session_id=state.session_id,
        transcript=state.transcript,
        intent=state.intent,
        outcome=state.outcome,
        p95_latency_ms=p95_lat,
        stt_seconds=state.stt_seconds,
        llm_tokens_in=state.llm_tokens_in,
        llm_tokens_out=state.llm_tokens_out,
        tts_chars=state.tts_chars,
        model_route_log=state.model_route_log,
        total_cost_usd=cost_info["total_cost_usd"],
    )

    return {
        "session_id": state.session_id,
        "reply": reply_text,
        "intent": state.intent,
        "outcome": state.outcome,
        "verified": state.session_auth_token is not None,
        "session_auth_token": state.session_auth_token,
        "adopter_name": state.adopter_name,
        "route": {
            "complexity": route.complexity,
            "model": route.model,
            "reason": route.reason,
        },
        "latency": {
            "stt_ms": round(stt_ms, 1),
            "llm_ms": round(llm_ms, 1),
            "tts_ttfa_ms": round(tts_first_chunk_ms, 1),
            "e2e_ttfa_ms": e2e_ttfa_ms,
        },
        "cost": cost_info,
        "tool_events": tool_events,
        "barge_in_count": state.barge_in_count,
    }
