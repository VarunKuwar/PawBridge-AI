"""FastAPI server for PawBridge AI — Centralized Pet Adoption Platform & Production AI Voice Agent."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Callable, TypeVar

from fastapi import FastAPI, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend import improvement_engine, telemetry, workflows
from backend.config import PROJECT_ROOT, get_fault_state, settings, update_fault_state
from backend.schemas import (
    BookVisitRequest,
    CallLogCreateRequest,
    CancelVisitRequest,
    CreateApplicationRequest,
    CreatePetRequest,
    FaultInjectionUpdateRequest,
    HandoffRequest,
    ImprovementAnalyzeRequest,
    RescheduleVisitRequest,
    UpdateApplicationStatusRequest,
    UpdatePetRequest,
    VerifyAdopterRequest,
    VoiceTurnRequest,
)
from backend.seed import seed_database
from knowledge_base.rag_engine import load_kb_entries, search_kb
from voice_agent.livekit_worker import generate_livekit_participant_token
from voice_agent.orchestrator import process_voice_turn, session_manager
from voice_agent.providers import active_provider_info, get_stt_provider

T = TypeVar("T")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    seed_database()
    yield


app = FastAPI(
    title="PawBridge AI API",
    version="2.0.0",
    description="Centralized Pet Adoption Platform & Production AI Voice Agent API.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


async def _run_with_timeout(fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    """Enforce strict backend timeout guard for deterministic recovery."""
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(fn, *args, **kwargs),
            timeout=settings.tool_timeout_seconds,
        )
    except asyncio.TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail={
                "status": "TIMEOUT",
                "message": "The shelter system timed out before completing the request. No booking or change was confirmed.",
            },
        ) from exc


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "status": "ok",
        "service": "pawbridge-ai",
        "providers": active_provider_info(),
        "fault_injection": get_fault_state(),
    }


# ==============================================================================
# Pet Catalog & Shelters
# ==============================================================================

@app.get("/api/shelters")
async def api_shelters() -> dict[str, Any]:
    return {"shelters": await asyncio.to_thread(workflows.list_shelters)}


@app.get("/api/pets")
async def api_list_pets(
    species: str | None = Query(default=None),
    breed: str | None = Query(default=None),
    size: str | None = Query(default=None),
    max_age: int | None = Query(default=None),
    vaccinated_only: bool = Query(default=False),
    status: str | None = Query(default="all"),
    location: str | None = Query(default=None),
) -> dict[str, Any]:
    return await _run_with_timeout(
        workflows.search_adoptable_pets,
        species=species,
        breed=breed,
        size=size,
        max_age=max_age,
        vaccinated_only=vaccinated_only,
        status=status,
        location=location,
    )


@app.post("/api/pets")
async def api_create_pet(payload: CreatePetRequest) -> JSONResponse:
    res = await _run_with_timeout(workflows.create_pet, payload.model_dump())
    return JSONResponse(content=res, status_code=res.get("code", 201))


@app.patch("/api/pets/{pet_id}")
async def api_update_pet(pet_id: int, payload: UpdatePetRequest) -> JSONResponse:
    res = await _run_with_timeout(workflows.update_pet, pet_id, payload.model_dump(exclude_none=True))
    return JSONResponse(content=res, status_code=res.get("code", 200))


# ==============================================================================
# Identity Verification, Visit Slots & Bookings
# ==============================================================================

@app.post("/api/verify")
async def api_verify(payload: VerifyAdopterRequest) -> JSONResponse:
    res = await _run_with_timeout(
        workflows.verify_adopter_identity,
        phone=payload.phone,
        pin=payload.pin,
    )
    return JSONResponse(content=res, status_code=200 if res.get("verified") else 401)


@app.get("/api/slots")
async def api_check_slots(
    pet_id: int | None = Query(default=None),
    date: str | None = Query(default=None),
    include_booked: bool = Query(default=False),
) -> dict[str, Any]:
    return await _run_with_timeout(
        workflows.check_visit_slots,
        pet_id=pet_id,
        date=date,
        include_booked=include_booked,
    )


@app.post("/api/visits/book")
async def api_book_visit(payload: BookVisitRequest) -> JSONResponse:
    res = await _run_with_timeout(
        workflows.book_shelter_visit,
        session_auth_token=payload.session_auth_token,
        pet_id=payload.pet_id,
        slot_id=payload.slot_id,
    )
    return JSONResponse(content=res, status_code=res.get("code", 200))


@app.post("/api/visits/reschedule")
async def api_reschedule_visit(payload: RescheduleVisitRequest) -> JSONResponse:
    res = await _run_with_timeout(
        workflows.reschedule_shelter_visit,
        session_auth_token=payload.session_auth_token,
        booking_code=payload.booking_code,
        new_slot_id=payload.new_slot_id,
    )
    return JSONResponse(content=res, status_code=res.get("code", 200))


@app.post("/api/visits/cancel")
async def api_cancel_visit(payload: CancelVisitRequest) -> JSONResponse:
    res = await _run_with_timeout(
        workflows.cancel_shelter_visit,
        session_auth_token=payload.session_auth_token,
        booking_code=payload.booking_code,
        user_confirmed=payload.user_confirmed,
    )
    return JSONResponse(content=res, status_code=res.get("code", 200))


@app.get("/api/adopter/status")
async def api_adopter_status(session_auth_token: str = Query(...)) -> JSONResponse:
    res = await _run_with_timeout(
        workflows.get_application_status,
        session_auth_token=session_auth_token,
    )
    return JSONResponse(content=res, status_code=res.get("code", 200))


# ==============================================================================
# Adoption Applications & Human Coordinator Handoff
# ==============================================================================

@app.post("/api/applications")
async def api_create_application(payload: CreateApplicationRequest) -> JSONResponse:
    res = await _run_with_timeout(
        workflows.create_adoption_application,
        pet_id=payload.pet_id,
        home_type=payload.home_type,
        notes=payload.notes,
        adopter_id=payload.adopter_id,
        session_auth_token=payload.session_auth_token,
        phone=payload.phone,
    )
    return JSONResponse(content=res, status_code=res.get("code", 201))


@app.patch("/api/applications/{application_id}/status")
async def api_update_application_status(
    application_id: int,
    payload: UpdateApplicationStatusRequest,
) -> JSONResponse:
    res = await _run_with_timeout(
        workflows.update_application_status,
        application_id=application_id,
        new_status=payload.status,
        notes=payload.notes,
    )
    return JSONResponse(content=res, status_code=res.get("code", 200))


@app.post("/api/handoff")
async def api_handoff(payload: HandoffRequest) -> JSONResponse:
    res = await _run_with_timeout(
        workflows.handoff_to_human_coordinator,
        session_id=payload.session_id,
        caller_phone=payload.caller_phone,
        summary=payload.summary,
        urgency=payload.urgency,
    )
    return JSONResponse(content=res, status_code=res.get("code", 200))


# ==============================================================================
# Shelter / Admin Dashboard & Fault Injection Controls
# ==============================================================================

@app.get("/api/admin/overview")
async def api_admin_overview() -> dict[str, Any]:
    overview = await asyncio.to_thread(workflows.list_admin_overview)
    overview["fault_injection"] = get_fault_state()
    overview["providers"] = active_provider_info()
    return overview


@app.get("/api/admin/fault-injection")
async def api_get_fault_injection() -> dict[str, Any]:
    return get_fault_state()


@app.post("/api/admin/fault-injection")
async def api_update_fault_injection(payload: FaultInjectionUpdateRequest) -> dict[str, Any]:
    return update_fault_state(
        simulate_api_timeout=payload.simulate_api_timeout,
        simulate_timeout_seconds=payload.simulate_timeout_seconds,
        simulate_slot_conflict=payload.simulate_slot_conflict,
        simulate_transfer_failure=payload.simulate_transfer_failure,
    )


# ==============================================================================
# Observability & Cost Dashboard
# ==============================================================================

@app.get("/api/observability/summary")
async def api_observability_summary() -> dict[str, Any]:
    return await asyncio.to_thread(telemetry.get_observability_summary)


@app.post("/api/call-logs")
async def api_record_call_log(payload: CallLogCreateRequest) -> dict[str, Any]:
    return await asyncio.to_thread(
        telemetry.record_call_log,
        session_id=payload.session_id,
        transcript=payload.transcript,
        intent=payload.intent,
        outcome=payload.outcome,
        p95_latency_ms=payload.p95_latency_ms,
        stt_seconds=payload.stt_seconds,
        llm_tokens_in=payload.llm_tokens_in,
        llm_tokens_out=payload.llm_tokens_out,
        tts_chars=payload.tts_chars,
        model_route_log=payload.model_route_log,
        total_cost_usd=payload.total_cost_usd,
    )


# ==============================================================================
# Knowledge Base & Grand Prize Self-Improving Voice Agent Studio
# ==============================================================================

@app.get("/api/kb/search")
async def api_kb_search(query: str = Query(...)) -> dict[str, Any]:
    return await asyncio.to_thread(search_kb, query)


@app.get("/api/kb/entries")
async def api_kb_entries() -> dict[str, Any]:
    entries = await asyncio.to_thread(load_kb_entries)
    return {"count": len(entries), "entries": entries}


@app.get("/api/improvements")
async def api_list_improvements() -> dict[str, Any]:
    proposals = await asyncio.to_thread(improvement_engine.list_proposals)
    return {"proposals": proposals}


@app.post("/api/improvements/analyze")
async def api_analyze_improvements(payload: ImprovementAnalyzeRequest | None = None) -> dict[str, Any]:
    req = payload or ImprovementAnalyzeRequest()
    return await asyncio.to_thread(
        improvement_engine.analyze_failed_calls,
        min_cluster_size=req.min_cluster_size,
        use_llm=req.use_llm,
    )


@app.post("/api/improvements/{proposal_id}/deploy")
async def api_deploy_improvement(proposal_id: int) -> JSONResponse:
    res = await asyncio.to_thread(improvement_engine.deploy_proposal, proposal_id)
    return JSONResponse(content=res, status_code=res.get("code", 200))


@app.post("/api/improvements/{proposal_id}/rollback")
async def api_rollback_improvement(proposal_id: int) -> JSONResponse:
    res = await asyncio.to_thread(improvement_engine.rollback_proposal, proposal_id)
    return JSONResponse(content=res, status_code=res.get("code", 200))


# ==============================================================================
# Live Voice Agent Endpoints (HTTP Turn, Barge-In, LiveKit Token & WebSocket)
# ==============================================================================

@app.post("/api/voice/turn")
async def api_voice_turn(payload: VoiceTurnRequest) -> dict[str, Any]:
    return await process_voice_turn(
        session_id=payload.session_id,
        user_text=payload.text,
        session_auth_token=payload.session_auth_token,
        caller_phone=payload.caller_phone,
        interrupted_previous=payload.interrupted_previous,
    )


@app.post("/api/voice/barge-in")
async def api_voice_barge_in(session_id: str = Query(...)) -> dict[str, Any]:
    return session_manager.trigger_barge_in(session_id)


@app.get("/api/voice/livekit-token")
async def api_livekit_token(
    room: str = Query(default="pawbridge-lobby"),
    identity: str = Query(default="adopter-browser"),
) -> dict[str, Any]:
    return generate_livekit_participant_token(room, identity)


@app.websocket("/ws/voice/{session_id}")
async def ws_voice_stream(websocket: WebSocket, session_id: str) -> None:
    """
    Real-time bidirectional voice stream supporting:
      - {"type": "user_text", "text": "...", "interrupted_previous": bool}
      - {"type": "barge_in"} -> immediately halts active TTS generation
      - binary audio frames -> transcribed via active STT provider (Deepgram Nova-2/3 / Mock)
    """
    await websocket.accept()
    stt = get_stt_provider()
    active_task: asyncio.Task[Any] | None = None

    await websocket.send_json(
        {
            "type": "session_ready",
            "session_id": session_id,
            "providers": active_provider_info(),
        }
    )

    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break
            if "bytes" in message and message["bytes"]:
                if active_task and not active_task.done():
                    session_manager.trigger_barge_in(session_id)
                    active_task.cancel()
                stt_res = await stt.transcribe_audio(message["bytes"])
                transcript = stt_res.get("text", "").strip()
                if transcript:
                    await websocket.send_json({"type": "stt_transcript", "text": transcript})
                    res = await process_voice_turn(session_id=session_id, user_text=transcript)
                    await websocket.send_json({"type": "agent_turn", **res})
            elif "text" in message and message["text"]:
                data = json.loads(message["text"])
                msg_type = data.get("type")
                if msg_type == "barge_in":
                    res = session_manager.trigger_barge_in(session_id)
                    if active_task and not active_task.done():
                        active_task.cancel()
                    await websocket.send_json({"type": "barge_in_ack", **res})
                elif msg_type == "user_text" and data.get("text"):
                    if active_task and not active_task.done():
                        session_manager.trigger_barge_in(session_id)
                        active_task.cancel()

                    async def _run_turn(payload_data: dict[str, Any]):
                        res = await process_voice_turn(
                            session_id=session_id,
                            user_text=payload_data["text"],
                            session_auth_token=payload_data.get("session_auth_token"),
                            caller_phone=payload_data.get("caller_phone"),
                            interrupted_previous=bool(payload_data.get("interrupted_previous", False)),
                        )
                        await websocket.send_json({"type": "agent_turn", **res})

                    active_task = asyncio.create_task(_run_turn(data))
    except WebSocketDisconnect:
        if active_task and not active_task.done():
            active_task.cancel()


# Serve built React frontend if dist exists
FRONTEND_DIST = Path(PROJECT_ROOT) / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str) -> FileResponse:
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.exists() and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
