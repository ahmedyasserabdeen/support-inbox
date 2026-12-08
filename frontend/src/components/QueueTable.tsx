import type { QueueItem } from "../types";
import { categoryLabel, percent, reasonLabel, statusLabel } from "../labels";

interface Props {
  items: QueueItem[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}

// What the row tint, the flag and the badge colors mean, so a reviewer needn't ask.
function Legend() {
  return (
    <p className="legend">
      <span>
        <span className="swatch" aria-hidden="true" /> ⚑ escalated, waiting for review
      </span>
      <span>⚑ on a plain row: escalated, already decided (hover ⚑ for the reasons)</span>
      <span>
        Priority <span className="badge priority-urgent">urgent</span>{" "}
        <span className="badge priority-high">high</span>
      </span>
      <span>
        Status <span className="badge status-pending_review">Pending review</span>{" "}
        <span className="badge status-approved">Approved</span>{" "}
        <span className="badge status-rejected">Rejected</span>
      </span>
    </p>
  );
}

export function QueueTable({ items, selectedId, onSelect }: Props) {
  if (items.length === 0) {
    return <p className="muted">No tickets match this filter.</p>;
  }
  return (
    <>
      <Legend />
      <table className="queue">
        <thead>
          <tr>
            <th aria-label="Escalated" title="Escalated">
              ⚑
            </th>
            <th>ID</th>
            <th>Subject</th>
            <th>Status</th>
            <th>Category</th>
            <th>Priority</th>
            <th>Conf.</th>
          </tr>
        </thead>
        <tbody>
          {items.map((item) => (
            <tr
              key={item.id}
              className={[
                item.id === selectedId ? "selected" : "",
                item.escalate && item.status === "pending_review" ? "escalated" : "",
              ].join(" ")}
              onClick={() => onSelect(item.id)}
            >
              <td title={item.escalation_reasons.map(reasonLabel).join(", ")}>{item.escalate ? "⚑" : ""}</td>
              <td className="mono">{item.id}</td>
              <td className="subject">
                {item.subject || <span className="muted">(no subject)</span>}
              </td>
              <td>
                <span className={`badge status-${item.status}`}>{statusLabel(item.status)}</span>
              </td>
              <td>{categoryLabel(item.category)}</td>
              <td>
                {item.priority ? (
                  <span className={`badge priority-${item.priority}`}>{item.priority}</span>
                ) : (
                  "-"
                )}
              </td>
              <td>{percent(item.confidence)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  );
}
