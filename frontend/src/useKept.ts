import { useState } from "react";
import type { Fetched } from "./useApi";

/** Keep showing the last answer while the next one loads, so changing a control does not
 * blank the page. `stale` says the data is the old one, for the caller to dim. Nothing is
 * kept from another `group` (such as another pair). */
export function useKept<T>(result: Fetched<T>, group: string): [Fetched<T>, boolean] {
  const [last, setLast] = useState<{ group: string; data: T } | null>(null);
  if (result.state === "ready" && last?.data !== result.data) {
    setLast({ group, data: result.data });
  }
  if (result.state === "loading" && last?.group === group) {
    return [{ state: "ready", data: last.data, reload: result.reload }, true];
  }
  return [result, false];
}
