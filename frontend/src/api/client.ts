// Typed client for the support-inbox-assistant API.
import type {
  HealthResponse,
  QueueResponse,
  ReviewDecision,
  TicketRecord,
  TriageAllAccepted,
} from "../types";

const BASE = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const API = `${BASE}/api/v1`;

/** An error response from the API, with the request id to quote when reporting it. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;

  constructor(status: number, code: string, message: string, requestId: string | null) {
    super(message);
    this.status = status;
    this.code = code;
    this.requestId = requestId;
  }
}

interface ErrorBody {
  error?: { code?: string; message?: string; request_id?: string };
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
    });
  } catch {
    throw new ApiError(0, "network_error", "The API is not reachable.", null);
  }
  const requestId = response.headers.get("X-Request-ID");
  const text = await response.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!response.ok) {
    const error = (data as ErrorBody | null)?.error;
    throw new ApiError(
      response.status,
      error?.code ?? "http_error",
      error?.message ?? response.statusText,
      error?.request_id ?? requestId,
    );
  }
  return data as T;
}

const ticketUrl = (id: string): string => `${API}/tickets/${encodeURIComponent(id)}`;

export const api = {
  health: () => request<HealthResponse>(`${BASE}/health`),
  queue: () => request<QueueResponse>(`${API}/tickets`),
  ticket: (id: string) => request<TicketRecord>(ticketUrl(id)),
  triage: (id: string) => request<TicketRecord>(`${ticketUrl(id)}/triage`, { method: "POST" }),
  triageAll: () => request<TriageAllAccepted>(`${API}/tickets/triage-all`, { method: "POST" }),
  review: (id: string, decision: ReviewDecision) =>
    request<TicketRecord>(`${ticketUrl(id)}/review`, {
      method: "POST",
      body: JSON.stringify(decision),
    }),
};
