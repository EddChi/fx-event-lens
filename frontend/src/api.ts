// Types and fetch helpers for the read-only API (spec section 6.3).

export interface UpcomingEvent {
  release_at_utc: string;
  currency: string;
  title: string;
  impact: string;
  forecast: string | null;
  previous: string | null;
  event_code: string | null;
  occurrence_id: number | null;
  source: string;
}

export interface NewsItem {
  id: string;
  published_at_utc: string;
  headline: string;
  summary: string | null;
  source: string;
  url: string | null;
  category: string | null;
}

export interface Run {
  command: string;
  finished_at: string;
  summary: string | null;
}

export interface Health {
  database: string;
  last_runs: Run[];
}

export class ApiError extends Error {}

export async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(path, { signal });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError("Could not reach the API. Is `fxlens serve` running?");
  }
  if (!resp.ok) {
    throw new ApiError(`The API answered ${resp.status} for ${path}`);
  }
  return (await resp.json()) as T;
}
