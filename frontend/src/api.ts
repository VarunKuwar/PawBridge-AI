import type {
  FaultInjectionState,
  ImprovementProposal,
  ObservabilitySummary,
  Pet,
  Shelter,
  VisitSlot,
  VoiceTurnResponse,
} from "./types";

async function req<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await res.json();
  if (!res.ok && res.status >= 500) {
    throw new Error(data?.detail?.message || data?.message || `HTTP ${res.status}`);
  }
  return data as T;
}

export const api = {
  health: () => req<{ status: string; providers: Record<string, unknown>; fault_injection: FaultInjectionState }>("/health"),
  getShelters: () => req<{ shelters: Shelter[] }>("/api/shelters"),
  getPets: (params?: Record<string, string>) => {
    const qs = params ? "?" + new URLSearchParams(params).toString() : "";
    return req<{ count: number; pets: Pet[] }>(`/api/pets${qs}`);
  },
  createPet: (payload: Record<string, unknown>) =>
    req<{ status: string; pet?: Pet; message?: string }>("/api/pets", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updatePet: (petId: number, payload: Record<string, unknown>) =>
    req<{ status: string; pet?: Pet }>(`/api/pets/${petId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  getSlots: (petId?: number) =>
    req<{ count: number; slots: VisitSlot[] }>(petId ? `/api/slots?pet_id=${petId}` : "/api/slots"),
  verifyAdopter: (phone: string, pin: string) =>
    req<{
      verified: boolean;
      session_auth_token?: string;
      adopter?: { id: number; full_name: string; phone: string; email: string };
      message?: string;
    }>("/api/verify", {
      method: "POST",
      body: JSON.stringify({ phone, pin }),
    }),
  bookVisit: (session_auth_token: string, pet_id: number, slot_id: number) =>
    req<{ status: string; booking_code?: string; message?: string; alternatives?: VisitSlot[] }>(
      "/api/visits/book",
      {
        method: "POST",
        body: JSON.stringify({ session_auth_token, pet_id, slot_id }),
      }
    ),
  getAdopterStatus: (token: string) =>
    req<{
      status: string;
      adopter_name?: string;
      applications?: unknown[];
      appointments?: unknown[];
    }>(`/api/adopter/status?session_auth_token=${encodeURIComponent(token)}`),
  submitApplication: (payload: {
    session_auth_token?: string;
    phone?: string;
    pet_id: number;
    home_type: string;
    notes: string;
  }) =>
    req<{ status: string; message?: string; application?: unknown }>("/api/applications", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateApplicationStatus: (appId: number, status: string, notes?: string) =>
    req<{ status: string; message?: string }>(`/api/applications/${appId}/status`, {
      method: "PATCH",
      body: JSON.stringify({ status, notes }),
    }),
  getAdminOverview: () =>
    req<{
      appointments: unknown[];
      applications: unknown[];
      escalations: unknown[];
      fault_injection: FaultInjectionState;
      providers: Record<string, unknown>;
    }>("/api/admin/overview"),
  updateFaultInjection: (payload: Partial<FaultInjectionState>) =>
    req<FaultInjectionState>("/api/admin/fault-injection", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  getObservability: () => req<ObservabilitySummary>("/api/observability/summary"),
  getImprovements: () => req<{ proposals: ImprovementProposal[] }>("/api/improvements"),
  analyzeImprovements: () =>
    req<{ status: string; newly_created: number; proposals: ImprovementProposal[] }>(
      "/api/improvements/analyze",
      { method: "POST", body: JSON.stringify({ min_cluster_size: 1, use_llm: true }) }
    ),
  deployImprovement: (id: number) =>
    req<{ status: string; message?: string }>(`/api/improvements/${id}/deploy`, { method: "POST" }),
  rollbackImprovement: (id: number) =>
    req<{ status: string; message?: string }>(`/api/improvements/${id}/rollback`, { method: "POST" }),
  searchKb: (query: string) =>
    req<{ status: string; confidence: number; answer?: string; message?: string }>(
      `/api/kb/search?query=${encodeURIComponent(query)}`
    ),
  sendVoiceTurn: (payload: {
    session_id: string;
    text: string;
    session_auth_token?: string | null;
    caller_phone?: string | null;
    interrupted_previous?: boolean;
  }) =>
    req<VoiceTurnResponse>("/api/voice/turn", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  triggerBargeIn: (sessionId: string) =>
    req<{ status: string; barge_in_count: number }>(
      `/api/voice/barge-in?session_id=${encodeURIComponent(sessionId)}`,
      { method: "POST" }
    ),
  getLiveKitToken: (room = "pawbridge-lobby", identity = "adopter-browser") =>
    req<{ livekit_enabled: boolean; url?: string; token?: string; mode?: string }>(
      `/api/voice/livekit-token?room=${encodeURIComponent(room)}&identity=${encodeURIComponent(identity)}`
    ),
};
