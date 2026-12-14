import { useEffect, useState } from "react";
import { getJson } from "./api";

export type Loadable<T> =
  { state: "loading" } | { state: "error"; message: string } | { state: "ready"; data: T };

/** Fetch a path from the API once, and again whenever the path changes. A null path
 * waits (stays "loading"), for requests that depend on an earlier one. */
export function useApi<T>(path: string | null): Loadable<T> {
  const [result, setResult] = useState<Loadable<T>>({ state: "loading" });
  useEffect(() => {
    if (path === null) {
      setResult({ state: "loading" });
      return;
    }
    const controller = new AbortController();
    setResult({ state: "loading" });
    getJson<T>(path, controller.signal)
      .then((data) => setResult({ state: "ready", data }))
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setResult({ state: "error", message: err instanceof Error ? err.message : String(err) });
      });
    return () => controller.abort();
  }, [path]);
  return result;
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
