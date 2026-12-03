export interface Shelter {
  id: number;
  name: string;
  city: string;
  address: string;
  phone: string;
  visiting_hours: string;
}

export interface Pet {
  id: number;
  name: string;
  species: "dog" | "cat";
  breed: string;
  age_months: number;
  size: "small" | "medium" | "large";
  temperament: string;
  vaccinated: boolean;
  medical_notes: string;
  shelter_id: number;
  shelter_name: string;
  location: string;
  shelter_address: string;
  status: "available" | "pending" | "adopted";
  photo_url: string;
}

export interface VisitSlot {
  id: number;
  shelter_id: number;
  shelter_name: string;
  location: string;
  pet_id: number;
  pet_name: string;
  start_time: string;
  end_time: string;
  is_booked: boolean;
  version: number;
}

export interface AdopterApplication {
  id: number;
  adopter_id?: number;
  adopter_name?: string;
  adopter_phone?: string;
  pet_id: number;
  pet_name: string;
  pet_status?: string;
  species?: string;
  breed?: string;
  status: "submitted" | "under_review" | "approved" | "rejected";
  home_type: string;
  notes: string;
  updated_at: string;
}

export interface AppointmentRecord {
  id: number;
  booking_code: string;
  adopter_name?: string;
  adopter_phone?: string;
  pet_id: number;
  pet_name: string;
  slot_id: number;
  start_time: string;
  end_time: string;
  shelter_name: string;
  status: "confirmed" | "rescheduled" | "cancelled";
}

export interface EscalationRecord {
  id: number;
  ticket_id: string;
  adopter_phone: string;
  summary: string;
  transfer_status: "transferred" | "callback_queued";
  urgency: string;
  created_at: string;
}

export interface FaultInjectionState {
  simulate_api_timeout: boolean;
  simulate_timeout_seconds: number;
  simulate_slot_conflict: boolean;
  simulate_transfer_failure: boolean;
}

export interface CallLogRecord {
  id: number;
  session_id: string;
  transcript: { role: string; text: string }[];
  intent: string;
  outcome: "resolved" | "escalated" | "failed";
  p95_latency_ms: number;
  stt_seconds: number;
  llm_tokens_in: number;
  llm_tokens_out: number;
  tts_chars: number;
  total_cost_usd: number;
  total_cost_inr: number;
  cost_breakdown: {
    stt_cost_usd: number;
    llm_cost_usd: number;
    tts_cost_usd: number;
    total_cost_usd: number;
    total_cost_inr: number;
  };
  model_route_log: {
    turn?: number;
    complexity?: string;
    model?: string;
    reason?: string;
    stt_ms?: number;
    llm_ms?: number;
    tts_ttfa_ms?: number;
    latency_ms?: number;
    kb_status?: string;
    unanswered_query?: string;
  }[];
  created_at: string;
}

export interface ObservabilitySummary {
  total_calls: number;
  resolved_count: number;
  escalated_count: number;
  failed_count: number;
  resolution_rate_pct: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  total_cost_usd: number;
  total_cost_inr: number;
  cost_per_resolved_call_usd: number;
  cost_per_resolved_call_inr: number;
  cost_breakdown_usd: {
    stt: number;
    llm: number;
    tts: number;
  };
  model_routing: {
    fast_turns: number;
    strong_turns: number;
  };
  calls: CallLogRecord[];
}

export interface ImprovementProposal {
  id: number;
  cluster_theme: string;
  failed_call_ids: number[];
  proposed_kb_addition: {
    id: string;
    title: string;
    category: string;
    keywords: string[];
    content: string;
  };
  generated_test_case: {
    name: string;
    query: string;
    expected_status: string;
    expected_kb_id: string;
    pytest_snippet?: string;
    sandbox_validation?: {
      test_query: string;
      baseline_status: string;
      baseline_confidence: number;
      sandbox_status: string;
      sandbox_confidence: number;
      passed: boolean;
    };
  };
  validation_passed: boolean;
  status: "pending_approval" | "deployed" | "rolled_back";
  has_rollback_snapshot: boolean;
  created_at: string;
}

export interface VoiceTurnResponse {
  session_id: string;
  reply: string;
  intent: string;
  outcome: string;
  verified: boolean;
  session_auth_token: string | null;
  adopter_name: string | null;
  route: {
    complexity: string;
    model: string;
    reason: string;
  };
  latency: {
    stt_ms: number;
    llm_ms: number;
    tts_ttfa_ms: number;
    e2e_ttfa_ms: number;
  };
  cost: {
    total_cost_usd: number;
    total_cost_inr: number;
  };
  tool_events: { tool: string; result: Record<string, unknown> }[];
  barge_in_count: number;
}
