"""Centralized configuration and runtime fault-injection state for PawBridge AI."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
IS_VERCEL = os.getenv("VERCEL") == "1"
DEFAULT_DB_URL = (
    "sqlite:////tmp/pawbridge.db"
    if IS_VERCEL
    else f"sqlite:///{(PROJECT_ROOT / 'backend' / 'pawbridge.db').as_posix()}"
)


class Settings(BaseSettings):
    """Application settings loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = DEFAULT_DB_URL
    tool_timeout_seconds: float = 4.0
    jwt_secret: str = "pawbridge-dev-secret-change-in-production"
    session_token_ttl_seconds: int = 900

    # Fault Injection defaults
    simulate_api_timeout: bool = False
    simulate_timeout_seconds: float = 5.5
    simulate_slot_conflict: bool = False
    simulate_transfer_failure: bool = False

    # Swappable Voice / AI Providers
    stt_provider: str = "deepgram"
    llm_provider: str = "gemini"
    tts_provider: str = "cartesia"
    voice_runtime: str = "livekit"

    # Smart Model Routing
    llm_fast_model: str = "gemini-2.5-flash"
    llm_strong_model: str = "gemini-2.5-pro"
    openai_fast_model: str = "gpt-4o-mini"
    openai_strong_model: str = "gpt-4o"

    # Provider API Keys
    deepgram_api_key: str = ""
    gemini_api_key: str = ""
    openai_api_key: str = ""
    cartesia_api_key: str = ""
    elevenlabs_api_key: str = ""

    # LiveKit
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""

    # Knowledge Base
    kb_storage_dir: str = str(PROJECT_ROOT / "knowledge_base" / "data")
    kb_similarity_threshold: float = 0.28

    # Server Ports
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000
    mcp_server_port: int = 8001


settings = Settings()


@dataclass
class FaultInjectionState:
    """Thread-safe runtime fault-injection flags controllable from Admin UI or tests."""

    simulate_api_timeout: bool = settings.simulate_api_timeout
    simulate_timeout_seconds: float = settings.simulate_timeout_seconds
    simulate_slot_conflict: bool = settings.simulate_slot_conflict
    simulate_transfer_failure: bool = settings.simulate_transfer_failure


_fault_lock = Lock()
fault_state = FaultInjectionState()


def get_fault_state() -> dict[str, bool | float]:
    """Return current fault-injection flags, honoring env overrides if explicitly set."""
    with _fault_lock:
        return {
            "simulate_api_timeout": _env_bool("SIMULATE_API_TIMEOUT", fault_state.simulate_api_timeout),
            "simulate_timeout_seconds": float(
                os.getenv("SIMULATE_TIMEOUT_SECONDS", str(fault_state.simulate_timeout_seconds))
            ),
            "simulate_slot_conflict": _env_bool("SIMULATE_SLOT_CONFLICT", fault_state.simulate_slot_conflict),
            "simulate_transfer_failure": _env_bool(
                "SIMULATE_TRANSFER_FAILURE", fault_state.simulate_transfer_failure
            ),
        }


def update_fault_state(
    *,
    simulate_api_timeout: bool | None = None,
    simulate_timeout_seconds: float | None = None,
    simulate_slot_conflict: bool | None = None,
    simulate_transfer_failure: bool | None = None,
) -> dict[str, bool | float]:
    """Update runtime fault-injection flags from the Admin dashboard or test harness."""
    with _fault_lock:
        if simulate_api_timeout is not None:
            fault_state.simulate_api_timeout = simulate_api_timeout
        if simulate_timeout_seconds is not None:
            fault_state.simulate_timeout_seconds = max(0.5, float(simulate_timeout_seconds))
        if simulate_slot_conflict is not None:
            fault_state.simulate_slot_conflict = simulate_slot_conflict
        if simulate_transfer_failure is not None:
            fault_state.simulate_transfer_failure = simulate_transfer_failure
        return {
            "simulate_api_timeout": fault_state.simulate_api_timeout,
            "simulate_timeout_seconds": fault_state.simulate_timeout_seconds,
            "simulate_slot_conflict": fault_state.simulate_slot_conflict,
            "simulate_transfer_failure": fault_state.simulate_transfer_failure,
        }


def _env_bool(name: str, fallback: bool) -> bool:
    val = os.getenv(name)
    if val is None:
        return fallback
    return val.strip().lower() in {"1", "true", "yes", "on"}


def get_database_url() -> str:
    """Resolve active SQLAlchemy database URL."""
    return os.getenv("DATABASE_URL") or settings.database_url
