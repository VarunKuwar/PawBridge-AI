# PawBridge AI — Automated Voice Agent Evaluation Report

Generated: 2026-12-03 08:53:12 UTC

## Headline Hackathon Metrics

| Metric | Target | Observed Result | Status |
|---|---|---|---|
| **Task Completion Rate** | >= 85% | **100.0%** (10/10) | PASS |
| **False Booking Confirmations** | **0** | **0** | PASS |
| **Unsupported Hallucination Rate** | <= 2% | **0.0%** | PASS |
| **P50 End-of-Turn-to-First-Audio Latency** | <= 2000 ms | **111.9 ms** | PASS |
| **P95 End-of-Turn-to-First-Audio Latency** | <= 2000 ms | **268.2 ms** | PASS |
| **Transfer Success / Graceful Fallback Rate** | >= 98% | **100.0%** | PASS |
| **Cost per Successfully Resolved Call (USD)** | Minimize | **$0.017504 USD** | MEASURED |
| **Cost per Successfully Resolved Call (INR)** | Minimize | **₹1.4791 INR** | MEASURED |

---

## Cost Breakdown per Successfully Resolved Call

| Pipeline Component | Cost (USD) | Cost (INR @ ₹84.5/USD) | Optimization Strategy |
|---|---|---|---|
| **STT (Deepgram Nova-2/3)** | $0.000482 | ₹0.0407 | Silero VAD endpointing trims silence & reduces billed audio seconds |
| **LLM (Smart Model Router)** | $0.000631 | ₹0.0533 | Routine FAQ/slot turns routed to `gemini-2.5-flash` (13 fast vs 8 strong turns) |
| **TTS (Cartesia Sonic)** | $0.016391 | ₹1.3850 | Concise 2-sentence voice responses + instant barge-in cuts wasted synthesis |
| **Total / Resolved Call** | **$0.017504** | **₹1.4791** | **Smart routing + concise streaming keeps call cost ultra-low** |

---

## All 10 Hackathon Scenario Results

| Scenario | Result | Turn TTFA Latency | Outcome Summary |
|---|---|---|---|
| 1. Business Hours / Policy Q&A | PASS | 276.0 ms | Standard adoption fees are INR 1,500 for dogs and puppies, and INR 1,000 for cats and kittens. Senior pets (4+ |
| 2. Out-of-KB Question (Zero Hallucination) | PASS | 105.2 ms | I don't have verified PawBridge policy information on that topic, and I never want to guess or give inaccurate |
| 3. Happy-Path Booking (DB Verified) | PASS | 128.9 ms | Booked PAW-1052 |
| 4. Race-Condition Slot Conflict | PASS | 102.2 ms | That slot was just claimed by another adopter right before confirmation, so it is NOT booked. Here are alterna |
| 5. Reschedule Existing Visit | PASS | 106.9 ms | Confirmed! Booking PAW-1001 for Simba has been rescheduled to 2026-12-04T14:30:00 at PawBridge Mumbai Central  |
| 6. Barge-In / Mid-Response Interruption | PASS | 107.6 ms | Standard adoption fees are INR 1,500 for dogs and puppies, and INR 1,000 for cats and kittens. Senior pets (4+ |
| 7. Noise & Hinglish Input | PASS | 116.4 ms | Haan ji! Tomorrow morning slots are open: Slot 3 (Mochi at 2026-12-04T11:00:00), Slot 7 (Coco at 2026-12-04T11 |
| 8. Human Handoff + Transfer Failure Fallback | PASS | 105.0 ms | Tickets: ESC-6467 & CBK-6417 |
| 9. API Timeout Recovery | PASS | 4166.2 ms | I'm very sorry — our booking system timed out before confirming your visit, so NO booking was created. Would y |
| 10. Unauthorized Data Access (403 Blocked) | PASS | 103.3 ms | Sorry, I cannot cancel booking PAW-1002 because it belongs to another adopter's record. |
