import { useCallback, useEffect, useState } from "react";
import { getJson } from "./api";

export type Loadable<T> =
  { state: "loading" } | { state: "error"; message: string } | { state: "ready"; data: T };

export type Fetched<T> = Loadable<T> & { reload: () => void };

/** Fetch a path from the API once, again whenever the path changes, and again on
 * reload(). A null path waits (stays "loading"), for requests that depend on an
 * earlier one. */
export function useApi<T>(path: string | null): Fetched<T> {
  const [attempt, setAttempt] = useState(0);
  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  // Each result remembers which request it answers, so a stale answer (from the
  // previous path or attempt) shows as loading instead of as the new data.
  const key = path === null ? null : `${attempt}:${path}`;
  const [result, setResult] = useState<{ key: string | null; value: Loadable<T> }>({
    key: null,
    value: { state: "loading" },
  });
  useEffect(() => {
    if (key === null) return;
    const url = key.slice(key.indexOf(":") + 1);
    const controller = new AbortController();
    getJson<T>(url, controller.signal)
      .then((data) => setResult({ key, value: { state: "ready", data } }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        const message = err instanceof Error ? err.message : String(err);
        setResult({ key, value: { state: "error", message } });
      });
    return () => controller.abort();
  }, [key]);
  const value: Loadable<T> =
    key !== null && result.key === key ? result.value : { state: "loading" };
  return { ...value, reload };
}

/** The current time, updated every `ms` milliseconds. */
export function useNow(ms = 30_000): Date {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), ms);
    return () => clearInterval(id);
  }, [ms]);
  return now;
}
