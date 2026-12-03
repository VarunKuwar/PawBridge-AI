import React, { useEffect, useRef, useState } from "react";
import {
  Mic,
  MicOff,
  Send,
  ShieldCheck,
  Volume2,
  VolumeX,
  Hand,
} from "lucide-react";
import { api } from "../api";
import type { VoiceTurnResponse } from "../types";

interface TranscriptMsg {
  id: string;
  role: "user" | "assistant";
  text: string;
  model?: string;
  complexity?: string;
  latencyMs?: number;
  tools?: string[];
  bargeIn?: boolean;
}

interface VoiceWidgetProps {
  sessionToken: string | null;
  onVerifiedToken: (token: string, adopterName: string) => void;
  onDataMutated: () => void;
  onVoiceActivityChange?: (active: boolean) => void;
}

const QUICK_PHRASES = [
  "What are your shelter visiting hours and dog adoption fee?",
  "Bhaiya mujhe kal subah puppy dekhne aana hai, 11 baje slot hai kya?",
  "Verify +919820111001 PIN 1234",
  "Book visit slot 1 for pet 1",
  "Do you offer exotic reptile iguana boarding?",
  "Connect me to a human coordinator",
];

export const VoiceWidget: React.FC<VoiceWidgetProps> = ({
  sessionToken,
  onVerifiedToken,
  onDataMutated,
  onVoiceActivityChange,
}) => {
  const [sessionId] = useState(() => `call-${Math.random().toString(36).slice(2, 8)}`);
  const [wsConnected, setWsConnected] = useState(false);
  const [transportMode, setTransportMode] = useState<"WebSocket-RTC" | "LiveKit-Cloud" | "HTTP-Stream">("WebSocket-RTC");
  const [isListening, setIsListening] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [bargeInFlash, setBargeInFlash] = useState(false);
  const [ttsMuted, setTtsMuted] = useState(false);
  const [inputText, setInputText] = useState("");
  const [loading, setLoading] = useState(false);
  const [lastLatencyMs, setLastLatencyMs] = useState<number | null>(null);
  const [lastModel, setLastModel] = useState<string>("gemini-2.5-flash");
  const [lastCostInr, setLastCostInr] = useState<number | null>(null);
  const [adopterName, setAdopterName] = useState<string | null>(null);
  const [messages, setMessages] = useState<TranscriptMsg[]>([
    {
      id: "welcome",
      role: "assistant",
      text: "Namaste — welcome to PawBridge Concierge. Ask about shelter hours, available pets, Hinglish slot checks, or verify your phone and 4-digit PIN to book a visit.",
      model: "gemini-2.5-flash",
      complexity: "routine",
    },
  ]);

  const wsRef = useRef<WebSocket | null>(null);
  const recognitionRef = useRef<any>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const isSpeakingRef = useRef(false);

  useEffect(() => {
    isSpeakingRef.current = isSpeaking;
    onVoiceActivityChange?.(isListening || isSpeaking || loading);
  }, [isSpeaking, isListening, loading, onVoiceActivityChange]);

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    api.getLiveKitToken(sessionId).then((res) => {
      if (res.livekit_enabled) setTransportMode("LiveKit-Cloud");
    }).catch(() => {});

    const isServerlessHost = window.location.hostname.endsWith(".vercel.app");
    if (isServerlessHost) {
      setTransportMode("HTTP-Stream");
      setWsConnected(true);
      return () => {
        window.speechSynthesis?.cancel();
      };
    }

    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    const ws = new WebSocket(`${proto}://${window.location.host}/ws/voice/${sessionId}`);
    wsRef.current = ws;

    ws.onopen = () => setWsConnected(true);
    ws.onerror = () => {
      setTransportMode("HTTP-Stream");
      setWsConnected(true);
    };
    ws.onclose = () => {
      setTransportMode((prev) => (prev === "HTTP-Stream" ? "HTTP-Stream" : prev));
    };
    ws.onmessage = (evt) => {
      try {
        const data = JSON.parse(evt.data);
        if (data.type === "agent_turn") {
          handleAgentResponse(data as VoiceTurnResponse);
        } else if (data.type === "barge_in_ack") {
          setBargeInFlash(true);
          setTimeout(() => setBargeInFlash(false), 1400);
        }
      } catch {
        // ignore malformed frames
      }
    };
    return () => {
      ws.close();
      window.speechSynthesis?.cancel();
    };
  }, [sessionId]);

  const speakReply = (text: string) => {
    if (ttsMuted || typeof window === "undefined" || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = "en-IN";
    utter.rate = 1.04;
    utter.onstart = () => setIsSpeaking(true);
    utter.onend = () => setIsSpeaking(false);
    utter.onerror = () => setIsSpeaking(false);
    window.speechSynthesis.speak(utter);
  };

  const triggerBargeIn = () => {
    window.speechSynthesis?.cancel();
    setIsSpeaking(false);
    setBargeInFlash(true);
    setTimeout(() => setBargeInFlash(false), 1400);
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: "barge_in" }));
    } else {
      api.triggerBargeIn(sessionId).catch(() => {});
    }
  };

  const handleAgentResponse = (res: VoiceTurnResponse) => {
    setLoading(false);
    setLastLatencyMs(res.latency.e2e_ttfa_ms);
    setLastModel(res.route.model);
    setLastCostInr(res.cost.total_cost_inr);
    if (res.verified && res.session_auth_token) {
      setAdopterName(res.adopter_name);
      onVerifiedToken(res.session_auth_token, res.adopter_name || "Verified Adopter");
    }
    const toolNames = (res.tool_events || []).map((t) => t.tool);
    if (
      toolNames.some((t) =>
        ["book_shelter_visit", "reschedule_shelter_visit", "cancel_shelter_visit", "handoff_to_human_coordinator"].includes(t)
      )
    ) {
      onDataMutated();
    }
    setMessages((prev) => [
      ...prev,
      {
        id: `a-${Date.now()}-${Math.random()}`,
        role: "assistant",
        text: res.reply,
        model: res.route.model,
        complexity: res.route.complexity,
        latencyMs: res.latency.e2e_ttfa_ms,
        tools: toolNames,
      },
    ]);
    speakReply(res.reply);
  };

  const sendTextTurn = async (textOverride?: string) => {
    const text = (textOverride ?? inputText).trim();
    if (!text) return;
    const interrupted = isSpeakingRef.current;
    if (interrupted) {
      triggerBargeIn();
    }
    setInputText("");
    setLoading(true);
    setMessages((prev) => [
      ...prev,
      {
        id: `u-${Date.now()}`,
        role: "user",
        text,
        bargeIn: interrupted,
      },
    ]);

    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(
        JSON.stringify({
          type: "user_text",
          text,
          session_auth_token: sessionToken,
          interrupted_previous: interrupted,
        })
      );
    } else {
      try {
        const res = await api.sendVoiceTurn({
          session_id: sessionId,
          text,
          session_auth_token: sessionToken,
          interrupted_previous: interrupted,
        });
        handleAgentResponse(res);
      } catch (err) {
        setLoading(false);
        setMessages((prev) => [
          ...prev,
          { id: `err-${Date.now()}`, role: "assistant", text: `Error: ${(err as Error).message}` },
        ]);
      }
    }
  };

  const toggleMic = () => {
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec) {
      alert("Browser SpeechRecognition is unavailable in this browser; please type or use Chrome/Edge.");
      return;
    }
    if (isListening) {
      recognitionRef.current?.stop();
      setIsListening(false);
      return;
    }
    if (isSpeakingRef.current) {
      triggerBargeIn();
    }
    const rec = new SpeechRec();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onstart = () => setIsListening(true);
    rec.onend = () => setIsListening(false);
    rec.onerror = () => setIsListening(false);
    rec.onresult = (event: any) => {
      const spoken = event.results?.[0]?.[0]?.transcript;
      if (spoken) {
        sendTextTurn(spoken);
      }
    };
    recognitionRef.current = rec;
    rec.start();
  };

  const audioActive = isListening || isSpeaking;

  return (
    <section
      id="concierge-panel"
      className="flex flex-col overflow-hidden rounded-xl border border-[#E6E0D6] bg-[#FFFFFF]"
    >
      {/* Calm Studio Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-[#E6E0D6] px-6 py-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h3 className="font-display text-lg font-medium text-[#1E1B18]">PawBridge Concierge</h3>
            <span className="inline-flex items-center gap-1.5 rounded-md bg-[#EAF2ED] px-2 py-0.5 text-[11px] font-medium text-[#3F6A52]">
              <span className={`h-1.5 w-1.5 rounded-full ${wsConnected ? "bg-[#3F6A52]" : "bg-[#B47420]"}`} />
              {transportMode}
            </span>
          </div>
          <p className="mt-0.5 text-xs text-[#686158]">
            English &amp; Hinglish voice desk · Verified shelter booking
          </p>
        </div>

        {/* Minimal Terracotta Audio Waveform Bar + Barge-In Indicator */}
        <div className="flex items-center gap-3">
          {bargeInFlash && (
            <span className="rounded-md bg-[#FBECEC] px-2.5 py-1 text-[11px] font-medium text-[#B53D3D]">
              Interrupted playback
            </span>
          )}
          <div
            className="flex h-6 items-center gap-1 rounded-md border border-[#E6E0D6] bg-[#F2EFE9] px-2.5"
            title={audioActive ? "Voice audio active" : "Audio idle"}
          >
            {[0, 1, 2, 3, 4].map((bar) => (
              <span
                key={bar}
                style={{
                  animationDelay: `${bar * 120}ms`,
                }}
                className={`w-[3px] rounded-full transition-all duration-150 ${
                  audioActive ? "voice-wave-bar h-4 bg-[#C45732]" : "h-1.5 bg-[#CFC6B8]"
                }`}
              />
            ))}
          </div>
        </div>
      </div>

      {/* Verification Status Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E6E0D6] bg-[#F2EFE9]/60 px-6 py-2.5 text-xs">
        <div className="flex items-center gap-2">
          <ShieldCheck
            className={`h-4 w-4 ${sessionToken ? "text-[#3F6A52]" : "text-[#686158]"}`}
            strokeWidth={1.75}
          />
          <span className={sessionToken ? "font-medium text-[#3F6A52]" : "text-[#686158]"}>
            {sessionToken
              ? `Verified caller: ${adopterName || "Active session"}`
              : "Unverified session (PIN needed to book or modify visits)"}
          </span>
        </div>

        {(isSpeaking || bargeInFlash) && (
          <button
            onClick={triggerBargeIn}
            className="inline-flex items-center gap-1.5 rounded-md border border-[#B53D3D]/30 bg-[#FBECEC] px-2.5 py-1 text-[11px] font-semibold text-[#B53D3D] transition-colors duration-150 hover:bg-[#FBECEC]/80"
          >
            <Hand className="h-3 w-3" /> Barge-In / Interrupt
          </button>
        )}
      </div>

      {/* Clean Chat-Style Live Transcript */}
      <div ref={scrollRef} className="h-76 overflow-y-auto space-y-4 bg-[#FAF8F5]/50 p-6">
        {messages.map((m) => (
          <div key={m.id} className={`flex flex-col ${m.role === "user" ? "items-end" : "items-start"}`}>
            <span className="mb-1 text-[11px] font-medium text-[#686158]">
              {m.role === "user" ? "You" : "Concierge"}
              {m.bargeIn ? " · Interrupted" : ""}
            </span>
            <div
              className={`max-w-[88%] rounded-xl px-4 py-3 text-sm leading-relaxed ${
                m.role === "user"
                  ? "bg-[#C45732] text-white"
                  : "border border-[#E6E0D6] bg-[#FFFFFF] text-[#1E1B18]"
              }`}
            >
              <p>{m.text}</p>
            </div>
            {m.role === "assistant" && m.tools && m.tools.length > 0 && (
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                {m.tools.map((t, i) => (
                  <span
                    key={i}
                    className="font-mono-tabular rounded border border-[#E6E0D6] bg-[#F2EFE9] px-2 py-0.5 text-[10px] text-[#686158]"
                  >
                    {t}
                  </span>
                ))}
              </div>
            )}
          </div>
        ))}
        {loading && (
          <div className="text-xs text-[#686158]">Checking shelter records…</div>
        )}
      </div>

      {/* Sample Prompts Strip */}
      <div className="border-t border-[#E6E0D6] bg-[#FAF8F5] px-5 py-2.5">
        <div className="flex gap-2 overflow-x-auto pb-0.5">
          {QUICK_PHRASES.map((p, idx) => (
            <button
              key={idx}
              onClick={() => sendTextTurn(p)}
              className="shrink-0 rounded-md border border-[#E6E0D6] bg-[#FFFFFF] px-2.5 py-1 text-[11px] text-[#686158] transition-colors duration-150 hover:border-[#CFC6B8] hover:text-[#1E1B18]"
            >
              {p}
            </button>
          ))}
        </div>
      </div>

      {/* Tactile Input & Mic Controls */}
      <div className="flex items-center gap-2.5 border-t border-[#E6E0D6] bg-[#FFFFFF] px-5 py-3.5">
        <button
          onClick={toggleMic}
          className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border transition-colors duration-150 ${
            isListening
              ? "border-[#B53D3D] bg-[#B53D3D] text-white"
              : "border-[#E6E0D6] bg-[#F2EFE9] text-[#1E1B18] hover:border-[#CFC6B8]"
          }`}
          title={isListening ? "Stop Microphone" : "Speak (English / Hinglish)"}
        >
          {isListening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
        </button>

        <input
          id="concierge-input"
          value={inputText}
          onChange={(e) => setInputText(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && sendTextTurn()}
          placeholder="Ask a question or speak in English / Hinglish…"
          className="flex-1 rounded-lg border border-[#E6E0D6] bg-[#FAF8F5] px-3.5 py-2 text-sm text-[#1E1B18] placeholder-[#686158]/70 transition-colors duration-150 focus:border-[#C45732] focus:bg-[#FFFFFF] focus:outline-none"
        />

        <button
          onClick={() => setTtsMuted((v) => !v)}
          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg border border-[#E6E0D6] bg-[#FFFFFF] text-[#686158] transition-colors duration-150 hover:border-[#CFC6B8] hover:text-[#1E1B18]"
          title={ttsMuted ? "Unmute Audio" : "Mute Audio"}
        >
          {ttsMuted ? <VolumeX className="h-4 w-4" /> : <Volume2 className="h-4 w-4" />}
        </button>

        <button
          onClick={() => sendTextTurn()}
          className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-[#C45732] px-4 text-xs font-semibold text-white transition-colors duration-150 hover:bg-[#A84625]"
        >
          <Send className="h-3.5 w-3.5" /> Send
        </button>
      </div>

      {/* Discreet Monospace Telemetry Footer Pill */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E6E0D6] bg-[#F2EFE9] px-6 py-2 text-[11px] text-[#686158]">
        <span className="font-mono-tabular">
          P95 TTFA:{" "}
          <strong className="font-medium text-[#1E1B18]">
            {lastLatencyMs !== null ? `${lastLatencyMs} ms` : "—"}
          </strong>
          {lastCostInr !== null ? ` · ₹${lastCostInr.toFixed(3)}` : ""}
        </span>
        <span className="font-mono-tabular">
          Route: <strong className="font-medium text-[#1E1B18]">{lastModel}</strong>
        </span>
      </div>
    </section>
  );
};
