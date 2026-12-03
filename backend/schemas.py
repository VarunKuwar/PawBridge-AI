"""Pydantic request and response schemas for PawBridge AI APIs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class VerifyAdopterRequest(BaseModel):
    phone: str = Field(..., min_length=8, max_length=32)
    pin: str = Field(..., min_length=4, max_length=8)


class BookVisitRequest(BaseModel):
    session_auth_token: str = Field(..., min_length=10)
    pet_id: int = Field(..., ge=1)
    slot_id: int = Field(..., ge=1)


class RescheduleVisitRequest(BaseModel):
    session_auth_token: str = Field(..., min_length=10)
    booking_code: str = Field(..., min_length=4, max_length=20)
    new_slot_id: int = Field(..., ge=1)


class CancelVisitRequest(BaseModel):
    session_auth_token: str = Field(..., min_length=10)
    booking_code: str = Field(..., min_length=4, max_length=20)
    user_confirmed: bool = False


class HandoffRequest(BaseModel):
    session_id: str = Field(default="web-session")
    caller_phone: str = Field(..., min_length=6, max_length=32)
    summary: str = Field(..., min_length=5, max_length=2000)
    urgency: Literal["low", "normal", "high", "emergency"] = "normal"


class CreatePetRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    species: Literal["dog", "cat"]
    breed: str = Field(..., min_length=1, max_length=100)
    age_months: int = Field(..., ge=1, le=300)
    size: Literal["small", "medium", "large"]
    temperament: str = Field(..., min_length=2, max_length=200)
    vaccinated: bool = True
    medical_notes: str = Field(default="")
    shelter_id: int = Field(default=1, ge=1)
    status: Literal["available", "pending", "adopted"] = "available"
    photo_url: str = Field(default="")


class UpdatePetRequest(BaseModel):
    name: str | None = None
    breed: str | None = None
    age_months: int | None = Field(default=None, ge=1, le=300)
    size: Literal["small", "medium", "large"] | None = None
    temperament: str | None = None
    vaccinated: bool | None = None
    medical_notes: str | None = None
    status: Literal["available", "pending", "adopted"] | None = None
    photo_url: str | None = None


class CreateApplicationRequest(BaseModel):
    adopter_id: int | None = None
    session_auth_token: str | None = None
    phone: str | None = None
    pet_id: int = Field(..., ge=1)
    home_type: str = Field(..., min_length=2, max_length=60)
    notes: str = Field(default="")


class UpdateApplicationStatusRequest(BaseModel):
    status: Literal["submitted", "under_review", "approved", "rejected"]
    notes: str | None = None


class FaultInjectionUpdateRequest(BaseModel):
    simulate_api_timeout: bool | None = None
    simulate_timeout_seconds: float | None = None
    simulate_slot_conflict: bool | None = None
    simulate_transfer_failure: bool | None = None


class CallLogCreateRequest(BaseModel):
    session_id: str
    transcript: list[dict[str, Any]] = Field(default_factory=list)
    intent: str = "general"
    outcome: Literal["resolved", "escalated", "failed"] = "resolved"
    p95_latency_ms: float = 0.0
    stt_seconds: float = 0.0
    llm_tokens_in: int = 0
    llm_tokens_out: int = 0
    tts_chars: int = 0
    total_cost_usd: float = 0.0
    model_route_log: list[dict[str, Any]] = Field(default_factory=list)


class ImprovementAnalyzeRequest(BaseModel):
    min_cluster_size: int = Field(default=1, ge=1, le=20)
    use_llm: bool = True


class VoiceTurnRequest(BaseModel):
    session_id: str = Field(default="web-voice-1")
    text: str = Field(..., min_length=1, max_length=2000)
    session_auth_token: str | None = None
    caller_phone: str | None = None
    interrupted_previous: bool = False
