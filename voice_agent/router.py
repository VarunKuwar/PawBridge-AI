"""Smart Model Router: routes routine turns to fast/cheap models and complex turns to strong models."""

from __future__ import annotations

import re
from dataclasses import dataclass

from backend.config import settings

_COMPLEX_PATTERNS = [
    r"\breschedul",
    r"\bcancel",
    r"\bhuman\b|\bcoordinator\b|\bagent\b|\bescalat",
    r"\berror\b|\btimeout\b|\bfail|\bconflict\b|\bunavailable\b",
    r"\bother\b.*\bbooking|\bPAW-\d+",
    r"\bapplication\b|\bdispute\b|\bcomplaint\b|\bpolicy\b.*\bexception",
    r"\btravel\b|\bexport\b|\bcertificate\b|\breptile\b|\bexotic\b",
    r"\bbhaiya\b|\bkal\b|\bsubah\b|\bbaje\b|\bkya\b|\bmere\b|\bchahiye\b",
]


@dataclass
class RouteDecision:
    complexity: str  # "routine" | "complex"
    model: str
    reason: str


def select_model_for_turn(user_text: str, *, previous_error: bool = False) -> RouteDecision:
    """Choose fast vs strong LLM based on turn complexity to optimize Cost per Resolved Call."""
    text = (user_text or "").lower()
    use_openai = settings.llm_provider.lower() == "openai"
    fast_model = settings.openai_fast_model if use_openai else settings.llm_fast_model
    strong_model = settings.openai_strong_model if use_openai else settings.llm_strong_model

    if previous_error:
        return RouteDecision(
            complexity="complex",
            model=strong_model,
            reason="error_recovery_or_conflict",
        )

    for pattern in _COMPLEX_PATTERNS:
        if re.search(pattern, text):
            return RouteDecision(
                complexity="complex",
                model=strong_model,
                reason=f"matched_complex_pattern:{pattern}",
            )

    if len(text.split()) > 22:
        return RouteDecision(
            complexity="complex",
            model=strong_model,
            reason="multi_clause_utterance",
        )

    return RouteDecision(
        complexity="routine",
        model=fast_model,
        reason="routine_faq_or_lookup",
    )
