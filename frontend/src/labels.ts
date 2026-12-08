// Human-readable labels for codes the API returns.

const REASONS: Record<string, string> = {
  low_confidence: "Low confidence",
  fallback_used: "Model output unusable: rule-based fallback",
  prompt_injection_suspected: "Possible prompt injection",
  security_category: "Security report",
};

const FLAGS: Record<string, string> = {
  empty_input: "Empty message",
  truncated: "Text truncated",
  injection_suspected: "Injection suspected",
  malformed_record: "Malformed record",
};

const STATUSES: Record<string, string> = {
  new: "New",
  triaging: "Triaging",
  pending_review: "Pending review",
  approved: "Approved",
  rejected: "Rejected",
};

export const reasonLabel = (code: string): string => REASONS[code] ?? code;
export const flagLabel = (code: string): string => FLAGS[code] ?? code;
export const statusLabel = (code: string): string => STATUSES[code] ?? code;
export const categoryLabel = (code: string | null): string =>
  code ? code.replace("_", " ") : "-";
export const percent = (value: number | null): string =>
  value === null ? "-" : `${Math.round(value * 100)}%`;
export const when = (iso: string | null): string =>
  iso ? new Date(iso).toLocaleString() : "-";
