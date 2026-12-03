"""LiveKit WebRTC Room Worker & Token Minting for PawBridge Concierge."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from backend.config import settings
from voice_agent.orchestrator import process_voice_turn, session_manager
from voice_agent.providers import _has_real_key, get_stt_provider, get_tts_provider

logger = logging.getLogger("pawbridge.livekit")


def generate_livekit_participant_token(room_name: str, identity: str) -> dict[str, Any]:
    """Mint a LiveKit WebRTC JWT access token for browser participants."""
    if not (_has_real_key(settings.livekit_api_key) and _has_real_key(settings.livekit_api_secret)):
        return {
            "livekit_enabled": False,
            "mode": "websocket_webrtc_fallback",
            "ws_endpoint": f"/ws/voice/{room_name}",
            "message": "LiveKit cloud keys not configured; using low-latency WebSocket voice stream.",
        }

    from livekit import api

    token = (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_name(identity)
        .with_grants(api.VideoGrants(room_join=True, room=room_name, can_publish=True, can_subscribe=True))
        .to_jwt()
    )
    return {
        "livekit_enabled": True,
        "url": settings.livekit_url,
        "room": room_name,
        "token": token,
        "ws_fallback": f"/ws/voice/{room_name}",
    }


async def run_livekit_worker() -> None:
    """
    Production LiveKit Room Worker using Deepgram Nova-2/3 STT + Smart LLM Router + Cartesia Sonic TTS
    and DataChannel/Audio barge-in interruption.
    """
    if not (_has_real_key(settings.livekit_api_key) and _has_real_key(settings.livekit_api_secret)):
        logger.warning("LIVEKIT credentials missing in .env; skipping LiveKit Cloud worker startup.")
        return

    from livekit import rtc

    room = rtc.Room()
    stt = get_stt_provider()
    tts = get_tts_provider()

    @room.on("data_received")
    def on_data(data_packet: rtc.DataPacket):
        try:
            payload = json.loads(data_packet.data.decode("utf-8"))
        except Exception:
            return
        msg_type = payload.get("type")
        sid = payload.get("session_id") or room.name or "livekit-room"
        if msg_type == "barge_in":
            session_manager.trigger_barge_in(sid)
        elif msg_type == "user_text" and payload.get("text"):
            async def _handle():
                res = await process_voice_turn(session_id=sid, user_text=payload["text"])
                await room.local_participant.publish_data(
                    json.dumps({"type": "agent_turn", **res}).encode("utf-8"),
                    reliable=True,
                )
                # Stream TTS chunks if configured
                async for chunk in tts.synthesize_stream(res["reply"]):
                    if session_manager.get_or_create(sid).cancel_event.is_set():
                        break
                    await room.local_participant.publish_data(chunk, reliable=False)

            asyncio.create_task(_handle())

    token_info = generate_livekit_participant_token("pawbridge-lobby", "pawbridge-concierge-agent")
    await room.connect(settings.livekit_url, token_info["token"])
    logger.info("PawBridge LiveKit Worker connected to %s (STT=%s, TTS=%s)", settings.livekit_url, stt.name, tts.name)
    while True:
        await asyncio.sleep(1.0)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run_livekit_worker())
