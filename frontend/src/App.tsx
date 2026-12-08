import { useCallback, useEffect, useMemo, useState } from "react";

import { ApiError, api } from "./api/client";
import { QueueTable } from "./components/QueueTable";
import { TicketPanel } from "./components/TicketPanel";
import { statusLabel } from "./labels";
import type { QueueResponse, ReviewDecision, TicketRecord, TicketStatus } from "./types";

const POLL_MS = 2000;
const HEALTH_MS = 15000;
const FILTERS: Array<TicketStatus | "all"> = [
  "all",
  "pending_review",
  "new",
  "triaging",
  "approved",
  "rejected",
];

function describe(error: unknown): string {
  if (error instanceof ApiError) {
    return error.requestId ? `${error.message} (request ${error.requestId})` : error.message;
  }
  return "Unexpected error.";
}

export function App() {
  const [queue, setQueue] = useState<QueueResponse | null>(null);
  const [selected, setSelected] = useState<TicketRecord | null>(null);
  const [filter, setFilter] = useState<TicketStatus | "all">("all");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [healthy, setHealthy] = useState<boolean | null>(null);

  const loadQueue = useCallback(async () => {
    try {
      setQueue(await api.queue());
    } catch (err) {
      setError(describe(err));
    }
  }, []);

  const select = useCallback(async (id: string) => {
    try {
      setSelected(await api.ticket(id));
      setError(null);
    } catch (err) {
      setError(describe(err));
    }
  }, []);

  useEffect(() => {
    void loadQueue();
  }, [loadQueue]);

  // Poll while work is running in the background.
  const working =
    (queue?.triage_all_running ?? false) ||
    (queue?.items.some((item) => item.status === "triaging") ?? false);
  useEffect(() => {
    if (!working) return;
    const timer = window.setInterval(() => {
      void loadQueue();
      if (selected) void select(selected.ticket.id);
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [working, loadQueue, select, selected]);

  useEffect(() => {
    const check = () =>
      api
        .health()
        .then(() => setHealthy(true))
        .catch(() => setHealthy(false));
    check();
    const timer = window.setInterval(check, HEALTH_MS);
    return () => window.clearInterval(timer);
  }, []);

  const run = async (action: () => Promise<TicketRecord | void>) => {
    setBusy(true);
    setError(null);
    try {
      const record = await action();
      if (record) setSelected(record);
      await loadQueue();
    } catch (err) {
      setError(describe(err));
    } finally {
      setBusy(false);
    }
  };

  const triageAll = () =>
    run(async () => {
      await api.triageAll();
    });
  const triageOne = (id: string) => run(() => api.triage(id));
  const review = (id: string, decision: ReviewDecision) => run(() => api.review(id, decision));

  const items = useMemo(
    () => (queue?.items ?? []).filter((item) => filter === "all" || item.status === filter),
    [queue, filter],
  );
  const untriaged = queue?.counts["new"] ?? 0;

  return (
    <div className="app">
      <header className="topbar">
        <h1>Support inbox review</h1>
        <span className={`health ${healthy === false ? "down" : "up"}`}>
          {healthy === null ? "checking API..." : healthy ? "API online" : "API offline"}
        </span>
        <div className="spacer" />
        <span className="muted">
          {queue
            ? Object.entries(queue.counts)
                .map(([status, count]) => `${statusLabel(status)}: ${count}`)
                .join(" | ")
            : "loading..."}
        </span>
        <button
          type="button"
          disabled={busy || (queue?.triage_all_running ?? false) || untriaged === 0}
          onClick={() => void triageAll()}
        >
          {queue?.triage_all_running ? "Triaging all..." : `Triage all (${untriaged})`}
        </button>
      </header>

      {error && (
        <div className="error" role="alert">
          {error}
          <button type="button" className="link" onClick={() => setError(null)}>
            dismiss
          </button>
        </div>
      )}

      <main className="layout">
        <section className="queue-pane">
          <label className="filter">
            Show{" "}
            <select
              value={filter}
              onChange={(e) => setFilter(e.target.value as TicketStatus | "all")}
            >
              {FILTERS.map((value) => (
                <option key={value} value={value}>
                  {value === "all" ? "All tickets" : statusLabel(value)}
                </option>
              ))}
            </select>
          </label>
          <QueueTable
            items={items}
            selectedId={selected?.ticket.id ?? null}
            onSelect={(id) => void select(id)}
          />
        </section>
        <section className="detail-pane">
          {selected ? (
            <TicketPanel
              record={selected}
              busy={busy}
              onTriage={() => void triageOne(selected.ticket.id)}
              onReview={(decision) => void review(selected.ticket.id, decision)}
            />
          ) : (
            <p className="muted">
              Select a ticket. Escalated tickets waiting for review are listed first (⚑).
            </p>
          )}
        </section>
      </main>
    </div>
  );
}
