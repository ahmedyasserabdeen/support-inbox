// Mirrors the API's Pydantic models (src/utils/models.py, src/api/schemas/responses.py).

export const CATEGORIES = [
  "billing",
  "bug",
  "feature_request",
  "account",
  "security",
  "other",
] as const;
export const PRIORITIES = ["low", "medium", "high", "urgent"] as const;

export type Category = (typeof CATEGORIES)[number];
export type Priority = (typeof PRIORITIES)[number];
export type Source = "llm" | "fallback";
export type TicketStatus = "new" | "triaging" | "pending_review" | "approved" | "rejected";
export type ReviewAction = "approve" | "reject";

export interface Ticket {
  id: string;
  received_at: string | null;
  channel: string;
  sender: string;
  subject: string;
  body: string;
}

export interface TriageResult {
  category: Category;
  priority: Priority;
  summary: string;
  suggested_reply: string;
  confidence: number;
  escalate: boolean;
  escalation_reasons: string[];
  source: Source;
  flags: string[];
}

export interface ReviewDecision {
  action: ReviewAction;
  edited_reply?: string | null;
  category?: Category | null;
  priority?: Priority | null;
  note?: string | null;
}

export interface TicketRecord {
  ticket: Ticket;
  status: TicketStatus;
  flags: string[];
  triage: TriageResult | null;
  attempts: number;
  invalid_outputs: number;
  errors: string[];
  fallback_reason: string | null;
  guard_hits: string[];
  guard_ms: number;
  llm_latency_ms: number;
  triage_ms: number | null;
  review: ReviewDecision | null;
  final_category: Category | null;
  final_priority: Priority | null;
  final_reply: string | null;
  reviewed_at: string | null;
}

export interface QueueItem {
  id: string;
  subject: string;
  channel: string;
  sender: string;
  received_at: string | null;
  status: TicketStatus;
  category: Category | null;
  priority: Priority | null;
  confidence: number | null;
  escalate: boolean;
  escalation_reasons: string[];
  source: Source | null;
  flags: string[];
  summary: string | null;
}

export interface QueueResponse {
  items: QueueItem[];
  total: number;
  counts: Record<string, number>;
  triage_all_running: boolean;
}

export interface TriageAllAccepted {
  started: boolean;
  queued: number;
  running: boolean;
}

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  env: string;
  uptime_s: number;
}
