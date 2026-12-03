"""Swappable STT, LLM, and TTS provider abstractions controlled via .env."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, AsyncIterator

import httpx

from backend.config import settings


def _has_real_key(key: str) -> bool:
    return bool(key and not key.startswith("your_") and len(key.strip()) > 10)


class STTProvider(ABC):
    name: str

    @abstractmethod
    async def transcribe_audio(self, audio_bytes: bytes, language_hint: str = "en-IN") -> dict[str, Any]:
        """Transcribe audio bytes into text + confidence."""


class DeepgramSTTProvider(STTProvider):
    name = "deepgram-nova-2-multilingual"

    def __init__(self, api_key: str) -> None:
        self.api_key = api_key

    async def transcribe_audio(self, audio_bytes: bytes, language_hint: str = "en-IN") -> dict[str, Any]:
        if not _has_real_key(self.api_key) or not audio_bytes:
            return {"text": "", "confidence": 0.0, "provider": self.name, "mode": "no_key_or_empty"}

        url = "https://api.deepgram.com/v1/listen"
        params = {
            "model": "nova-2",
            "language": "multi",  # Supports English + Indian English + Hinglish code-switching
            "smart_format": "true",
            "punctuate": "true",
        }
        headers = {
            "Authorization": f"Token {self.api_key}",
            "Content-Type": "audio/webm",
        }
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.post(url, params=params, headers=headers, content=audio_bytes)
            resp.raise_for_status()
            data = resp.json()
        alt = (
            data.get("results", {})
            .get("channels", [{}])[0]
            .get("alternatives", [{}])[0]
        )
        return {
            "text": alt.get("transcript", ""),
            "confidence": float(alt.get("confidence", 0.0)),
            "provider": self.name,
            "mode": "live",
        }


class MockSTTProvider(STTProvider):
    name = "mock-stt"

    async def transcribe_audio(self, audio_bytes: bytes, language_hint: str = "en-IN") -> dict[str, Any]:
        return {"text": "", "confidence": 1.0, "provider": self.name, "mode": "browser_or_text"}


class TTSProvider(ABC):
    name: str

    @abstractmethod
    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        """Stream synthesized audio bytes for sub-200ms TTFA."""


class CartesiaTTSProvider(TTSProvider):
    name = "cartesia-sonic"

    def __init__(self, api_key: str, voice_id: str = "a0e99841-438c-4a64-b679-ae501e7d6091") -> None:
        self.api_key = api_key
        self.voice_id = voice_id

    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        if not _has_real_key(self.api_key) or not text.strip():
            return
        url = "https://api.cartesia.ai/tts/bytes"
        headers = {
            "X-API-Key": self.api_key,
            "Cartesia-Version": "2024-06-10",
            "Content-Type": "application/json",
        }
        payload = {
            "model_id": "sonic-english",
            "transcript": text,
            "voice": {"mode": "id", "id": self.voice_id},
            "output_format": {"container": "mp3", "bit_rate": 64000, "sample_rate": 24000},
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                resp.raise_for_status()
                async for chunk in resp.aiter_bytes(chunk_size=4096):
                    if chunk:
                        yield chunk


class ElevenLabsTTSProvider(TTSProvider):
    name = "elevenlabs-flash"

    def __init__(self, api_key: str, voice_id: str = "21m00Tcm4TlvDq8ikWAM") -> None:
        self.api_key = api_key
        self.voice_id = voice_id

    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        if not _has_real_key(self.api_key) or not text.strip():
            return
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{self.voice_id}/stream"
        headers = {"xi-api-key": self.api_key, "Content-Type": "application/json"}
        payload = {"text": text, "model_id": "eleven_flash_v2_5"}
        async with httpx.AsyncClient(timeout=10.0) as client:
            async with client.stream("POST", url, headers=headers, json=payload) as resp:
                resp.raise_for_status()
                async for chunk in resp.aiter_bytes(chunk_size=4096):
                    if chunk:
                        yield chunk


class MockTTSProvider(TTSProvider):
    name = "mock-tts"

    async def synthesize_stream(self, text: str) -> AsyncIterator[bytes]:
        if False:
            yield b""


def get_stt_provider() -> STTProvider:
    if settings.stt_provider.lower() == "deepgram" and _has_real_key(settings.deepgram_api_key):
        return DeepgramSTTProvider(settings.deepgram_api_key)
    return MockSTTProvider()


def get_tts_provider() -> TTSProvider:
    provider = settings.tts_provider.lower()
    if provider == "cartesia" and _has_real_key(settings.cartesia_api_key):
        return CartesiaTTSProvider(settings.cartesia_api_key)
    if provider == "elevenlabs" and _has_real_key(settings.elevenlabs_api_key):
        return ElevenLabsTTSProvider(settings.elevenlabs_api_key)
    return MockTTSProvider()


def active_provider_info() -> dict[str, Any]:
    """Return active provider configuration for observability & health checks."""
    llm_mode = "live" if (
        (settings.llm_provider == "gemini" and _has_real_key(settings.gemini_api_key))
        or (settings.llm_provider == "openai" and _has_real_key(settings.openai_api_key))
    ) else "deterministic_local"

    return {
        "stt_provider": get_stt_provider().name,
        "tts_provider": get_tts_provider().name,
        "llm_provider": settings.llm_provider,
        "llm_mode": llm_mode,
        "fast_model": settings.llm_fast_model if settings.llm_provider == "gemini" else settings.openai_fast_model,
        "strong_model": settings.llm_strong_model if settings.llm_provider == "gemini" else settings.openai_strong_model,
        "livekit_configured": _has_real_key(settings.livekit_api_key) and _has_real_key(settings.livekit_api_secret),
    }
