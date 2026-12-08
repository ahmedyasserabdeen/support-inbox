import type { ReviewDecision, TicketRecord } from "../types";
import { categoryLabel, flagLabel, percent, reasonLabel, statusLabel, when } from "../labels";
import { ReviewForm } from "./ReviewForm";

interface Props {
  record: TicketRecord;
  busy: boolean;
  onTriage: () => void;
  onReview: (decision: ReviewDecision) => void;
}

export function TicketPanel({ record, busy, onTriage, onReview }: Props) {
  const { ticket, triage } = record;
  return (
    <article className="panel">
      <header>
        <h2>
          <span className="mono">{ticket.id}</span> {ticket.subject || "(no subject)"}
        </h2>
        <span className={`badge status-${record.status}`}>{statusLabel(record.status)}</span>
      </header>
      <dl className="meta">
        <dt>From</dt>
        <dd>{ticket.sender || "-"}</dd>
        <dt>Channel</dt>
        <dd>{ticket.channel || "-"}</dd>
        <dt>Received</dt>
        <dd>{when(ticket.received_at)}</dd>
      </dl>
      {/* Ticket text is untrusted: rendered as plain text, never as HTML. */}
      <pre className="ticket-body">{ticket.body || "(empty message)"}</pre>

      {record.status === "new" && (
        <button type="button" disabled={busy} onClick={onTriage}>
          Triage this ticket
        </button>
      )}
      {record.status === "triaging" && <p className="muted">Triage in progress...</p>}

      {triage && (
        <section className="triage">
          <h3>Triage</h3>
          <div className="row">
            <span className="badge">{categoryLabel(triage.category)}</span>
            <span className={`badge priority-${triage.priority}`}>{triage.priority}</span>
            <span className="badge">confidence {percent(triage.confidence)}</span>
            <span className={`badge source-${triage.source}`}>
              {triage.source === "llm" ? "model" : "fallback rules"}
            </span>
          </div>
          <p className="summary">{triage.summary}</p>
          {triage.escalation_reasons.length > 0 && (
            <div className="row">
              <strong>Escalated:</strong>
              {triage.escalation_reasons.map((reason) => (
                <span key={reason} className="chip warn">
                  {reasonLabel(reason)}
                </span>
              ))}
            </div>
          )}
          {record.flags.length > 0 && (
            <div className="row">
              <strong>Flags:</strong>
              {record.flags.map((flag) => (
                <span key={flag} className="chip">
                  {flagLabel(flag)}
                </span>
              ))}
            </div>
          )}
          {(record.errors.length > 0 || record.fallback_reason) && (
            <details>
              <summary>
                Why: {record.attempts} model call(s), {record.invalid_outputs} rejected
              </summary>
              <ul>
                {record.errors.map((error) => (
                  <li key={error}>{error}</li>
                ))}
                {record.fallback_reason && <li>fallback: {record.fallback_reason}</li>}
              </ul>
            </details>
          )}
        </section>
      )}

      {triage && record.status === "pending_review" && (
        <ReviewForm ticketId={ticket.id} triage={triage} busy={busy} onSubmit={onReview} />
      )}

      {(record.status === "approved" || record.status === "rejected") && (
        <section className="decision">
          <h3>Decision: {statusLabel(record.status)}</h3>
          <p className="muted small">
            {when(record.reviewed_at)} - {categoryLabel(record.final_category)} /{" "}
            {record.final_priority}
          </p>
          {record.final_reply && <pre className="reply">{record.final_reply}</pre>}
          {record.review?.note && <p>Note: {record.review.note}</p>}
        </section>
      )}
    </article>
  );
}
