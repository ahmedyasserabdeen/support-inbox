import { useEffect, useState } from "react";

import type { Category, Priority, ReviewDecision, TriageResult } from "../types";
import { CATEGORIES, PRIORITIES } from "../types";
import { categoryLabel } from "../labels";

interface Props {
  ticketId: string;
  triage: TriageResult;
  busy: boolean;
  onSubmit: (decision: ReviewDecision) => void;
}

export function ReviewForm({ ticketId, triage, busy, onSubmit }: Props) {
  const [reply, setReply] = useState(triage.suggested_reply);
  const [category, setCategory] = useState<Category>(triage.category);
  const [priority, setPriority] = useState<Priority>(triage.priority);
  const [note, setNote] = useState("");

  // Reset the form when another ticket (or a new triage) is shown. Depend on the values,
  // not the triage object: polling replaces that object every few seconds while work runs,
  // and resetting on it would wipe the reviewer's edits.
  useEffect(() => {
    setReply(triage.suggested_reply);
    setCategory(triage.category);
    setPriority(triage.priority);
    setNote("");
  }, [ticketId, triage.suggested_reply, triage.category, triage.priority]);

  const decide = (action: ReviewDecision["action"]) => {
    const trimmedReply = reply.trim();
    onSubmit({
      action,
      edited_reply:
        action === "approve" && trimmedReply && trimmedReply !== triage.suggested_reply.trim()
          ? trimmedReply
          : null,
      category: category !== triage.category ? category : null,
      priority: priority !== triage.priority ? priority : null,
      note: note.trim() || null,
    });
  };

  return (
    <form className="review" onSubmit={(event) => event.preventDefault()}>
      <label htmlFor="reply">Reply to send after approval (edit freely)</label>
      <textarea id="reply" rows={8} value={reply} onChange={(e) => setReply(e.target.value)} />
      <div className="row">
        <label>
          Category
          <select value={category} onChange={(e) => setCategory(e.target.value as Category)}>
            {CATEGORIES.map((value) => (
              <option key={value} value={value}>
                {categoryLabel(value)}
              </option>
            ))}
          </select>
        </label>
        <label>
          Priority
          <select value={priority} onChange={(e) => setPriority(e.target.value as Priority)}>
            {PRIORITIES.map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
      </div>
      <label htmlFor="note">Note (optional)</label>
      <input id="note" value={note} maxLength={1000} onChange={(e) => setNote(e.target.value)} />
      <div className="actions">
        <button
          type="button"
          className="approve"
          disabled={busy || !reply.trim()}
          onClick={() => decide("approve")}
        >
          Approve
        </button>
        <button type="button" className="reject" disabled={busy} onClick={() => decide("reject")}>
          Reject
        </button>
      </div>
      <p className="muted small">Approving stores the final reply. Nothing is sent automatically.</p>
    </form>
  );
}
