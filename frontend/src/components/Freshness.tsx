import type { Health } from "../api";
import { ukDay, ukTime } from "../time";
import { useApi } from "../useApi";

/** "Calendar fetched Wed 16 Dec 14:11" from /api/health. Says nothing if unknown. */
export default function Freshness({ command, label }: { command: string; label: string }) {
  const health = useApi<Health>("/api/health");
  if (health.state !== "ready") return null;
  const run = health.data.last_runs.find((r) => r.command === command);
  if (!run) return null;
  return (
    <p className="muted small">
      {label} {ukDay(run.finished_at)} {ukTime(run.finished_at)}.
    </p>
  );
}
