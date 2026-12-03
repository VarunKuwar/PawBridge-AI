import React, { useEffect, useState } from "react";
import { api } from "../api";
import type { CallLogRecord, ObservabilitySummary } from "../types";

interface ObservabilityDashboardProps {
  refreshSignal: number;
}

export const ObservabilityDashboard: React.FC<ObservabilityDashboardProps> = ({ refreshSignal }) => {
  const [summary, setSummary] = useState<ObservabilitySummary | null>(null);
  const [selectedCall, setSelectedCall] = useState<CallLogRecord | null>(null);

  useEffect(() => {
    api.getObservability().then((data) => {
      setSummary(data);
      if (!selectedCall && data.calls.length > 0) {
        setSelectedCall(data.calls[0]);
      }
    });
  }, [refreshSignal]);

  if (!summary) {
    return <div className="text-sm text-[#686158]">Loading telemetry…</div>;
  }

  const totalBreakdown =
    summary.cost_breakdown_usd.stt + summary.cost_breakdown_usd.llm + summary.cost_breakdown_usd.tts || 1e-9;

  return (
    <div className="space-y-8">
      <div className="border-b border-[#E6E0D6] pb-6">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
          Unit Economics &amp; Latency
        </p>
        <h1 className="mt-1 font-display text-3xl font-medium text-[#1E1B18]">
          Observability &amp; Cost Telemetry
        </h1>
      </div>

      {/* Headline KPI Stat Cards (Zero decorative icons, crisp 1px borders, tabular-nums) */}
      <div className="grid grid-cols-1 gap-4 md:grid-cols-4">
        <div className="rounded-xl border border-[#3F6A52]/40 bg-[#FFFFFF] p-6">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[#3F6A52]">
            Cost / Resolved Call
          </div>
          <div className="font-mono-tabular mt-2.5 text-3xl font-semibold text-[#1E1B18]">
            ${summary.cost_per_resolved_call_usd.toFixed(4)}
          </div>
          <div className="font-mono-tabular mt-1 text-xs font-medium text-[#3F6A52]">
            ₹{summary.cost_per_resolved_call_inr.toFixed(3)} INR
          </div>
        </div>

        <div className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-6">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
            P50 / P95 TTFA Latency
          </div>
          <div className="font-mono-tabular mt-2.5 text-3xl font-semibold text-[#1E1B18]">
            {summary.p50_latency_ms}
            <span className="text-sm font-normal text-[#686158]">ms</span>
          </div>
          <div className="font-mono-tabular mt-1 text-xs text-[#686158]">
            P95: {summary.p95_latency_ms} ms (target ≤ 2000 ms)
          </div>
        </div>

        <div className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-6">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
            Call Outcomes ({summary.total_calls})
          </div>
          <div className="font-mono-tabular mt-2.5 text-3xl font-semibold text-[#1E1B18]">
            {summary.resolution_rate_pct}%
          </div>
          <div className="font-mono-tabular mt-1 text-xs text-[#686158]">
            {summary.resolved_count} resolved · {summary.escalated_count} escalated · {summary.failed_count} failed
          </div>
        </div>

        <div className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-6">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
            Smart Model Routing
          </div>
          <div className="font-mono-tabular mt-2.5 text-3xl font-semibold text-[#1E1B18]">
            {summary.model_routing.fast_turns}
            <span className="text-base font-normal text-[#686158]"> / {summary.model_routing.strong_turns}</span>
          </div>
          <div className="mt-1 text-xs text-[#686158]">
            Fast Flash turns vs. Strong Pro turns
          </div>
        </div>
      </div>

      {/* Cost Breakdown Bar */}
      <div className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-6">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
            Pipeline Cost Breakdown
          </span>
          <span className="font-mono-tabular text-xs font-medium text-[#1E1B18]">
            Total: ${summary.total_cost_usd.toFixed(5)} (₹{summary.total_cost_inr.toFixed(2)})
          </span>
        </div>
        <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-[#F2EFE9]">
          <div
            style={{ width: `${(summary.cost_breakdown_usd.stt / totalBreakdown) * 100}%` }}
            className="bg-[#B47420]"
            title="STT"
          />
          <div
            style={{ width: `${(summary.cost_breakdown_usd.llm / totalBreakdown) * 100}%` }}
            className="bg-[#C45732]"
            title="LLM"
          />
          <div
            style={{ width: `${(summary.cost_breakdown_usd.tts / totalBreakdown) * 100}%` }}
            className="bg-[#3F6A52]"
            title="TTS"
          />
        </div>
        <div className="font-mono-tabular mt-3 flex flex-wrap gap-6 text-xs text-[#686158]">
          <span className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-[#B47420]" />
            STT: ${summary.cost_breakdown_usd.stt.toFixed(5)}
          </span>
          <span className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-[#C45732]" />
            LLM: ${summary.cost_breakdown_usd.llm.toFixed(5)}
          </span>
          <span className="flex items-center gap-2">
            <span className="h-2 w-2 rounded-full bg-[#3F6A52]" />
            TTS: ${summary.cost_breakdown_usd.tts.toFixed(5)}
          </span>
        </div>
      </div>

      {/* Per-Call Trace Logs + Inspector */}
      <div className="grid grid-cols-1 gap-8 lg:grid-cols-12">
        <div className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] lg:col-span-6 overflow-hidden">
          <div className="border-b border-[#E6E0D6] bg-[#F2EFE9] px-6 py-3.5">
            <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
              Call Trace Logs
            </h3>
          </div>
          <div className="max-h-[460px] overflow-y-auto divide-y divide-[#E6E0D6]">
            {summary.calls.map((c) => {
              const dotColor =
                c.outcome === "resolved"
                  ? "bg-[#3F6A52]"
                  : c.outcome === "escalated"
                  ? "bg-[#B47420]"
                  : "bg-[#B53D3D]";
              const isSelected = selectedCall?.id === c.id;
              return (
                <button
                  key={c.id}
                  onClick={() => setSelectedCall(c)}
                  className={`flex h-14 w-full items-center justify-between px-6 text-left text-xs transition-colors duration-150 ${
                    isSelected ? "bg-[#F2EFE9]" : "bg-[#FFFFFF] hover:bg-[#FAF8F5]"
                  }`}
                >
                  <div className="min-w-0 pr-3">
                    <div className="font-mono-tabular font-semibold text-[#1E1B18] truncate">
                      {c.session_id}
                    </div>
                    <div className="mt-0.5 text-[11px] text-[#686158] truncate">
                      {c.intent} ·{" "}
                      <span className="font-mono-tabular">
                        {c.p95_latency_ms}ms · ₹{c.total_cost_inr.toFixed(3)}
                      </span>
                    </div>
                  </div>
                  <span className="inline-flex shrink-0 items-center gap-1.5 text-[11px] font-medium capitalize text-[#686158]">
                    <span className={`h-2 w-2 rounded-full ${dotColor}`} />
                    {c.outcome}
                  </span>
                </button>
              );
            })}
          </div>
        </div>

        <div className="rounded-xl border border-[#E6E0D6] bg-[#FFFFFF] p-6 lg:col-span-6 space-y-5">
          {selectedCall ? (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E6E0D6] pb-4">
                <div>
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
                    Trace Inspector
                  </div>
                  <h3 className="font-mono-tabular mt-0.5 text-sm font-semibold text-[#1E1B18]">
                    {selectedCall.session_id}
                  </h3>
                </div>
                <span className="font-mono-tabular text-xs font-semibold text-[#3F6A52]">
                  ${selectedCall.total_cost_usd.toFixed(5)} (₹{selectedCall.total_cost_inr.toFixed(3)})
                </span>
              </div>

              <div className="font-mono-tabular grid grid-cols-3 gap-3 rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] p-3.5 text-xs text-[#686158]">
                <div>
                  STT: <strong className="text-[#1E1B18]">{selectedCall.stt_seconds}s</strong>
                </div>
                <div>
                  Tokens:{" "}
                  <strong className="text-[#1E1B18]">
                    {selectedCall.llm_tokens_in}/{selectedCall.llm_tokens_out}
                  </strong>
                </div>
                <div>
                  TTS Chars: <strong className="text-[#1E1B18]">{selectedCall.tts_chars}</strong>
                </div>
              </div>

              <div className="space-y-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
                  Turn-by-Turn Routing &amp; Latency
                </div>
                <div className="divide-y divide-[#E6E0D6] rounded-lg border border-[#E6E0D6]">
                  {selectedCall.model_route_log.map((t, idx) => (
                    <div
                      key={idx}
                      className="font-mono-tabular flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-[11px]"
                    >
                      <span className="text-[#1E1B18]">
                        T{t.turn ?? idx + 1} · <strong>{t.model}</strong>{" "}
                        <span className="text-[#686158]">({t.complexity})</span>
                      </span>
                      <span className="text-[#3F6A52]">
                        {t.stt_ms ? `STT ${t.stt_ms} · LLM ${t.llm_ms} · TTS ${t.tts_ttfa_ms} · ` : ""}
                        Total {t.latency_ms}ms
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="space-y-2">
                <div className="text-[11px] font-semibold uppercase tracking-wider text-[#686158]">
                  Transcript
                </div>
                <div className="max-h-52 space-y-2 overflow-y-auto">
                  {selectedCall.transcript.map((m, idx) => (
                    <div
                      key={idx}
                      className="rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3.5 py-2 text-xs text-[#1E1B18]"
                    >
                      <span className="font-semibold uppercase text-[#686158] mr-1.5">
                        {m.role}:
                      </span>
                      {m.text}
                    </div>
                  ))}
                </div>
              </div>
            </>
          ) : (
            <p className="text-xs text-[#686158]">Select a call trace to inspect turn-by-turn breakdown.</p>
          )}
        </div>
      </div>
    </div>
  );
};
