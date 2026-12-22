// Passes an API request on to the FastAPI host with the key it asks for.

export interface ApiSettings {
  API_ORIGIN?: string; // https://<project>.vercel.app
  FXLENS_API_KEY?: string;
}

/** Only the path and query go on. Cookies and the sign-in token stay here. */
export function apiRequest(request: Request, settings: ApiSettings): Request | null {
  const { API_ORIGIN: origin, FXLENS_API_KEY: key } = settings;
  if (!origin || !key) return null;
  const { pathname, search } = new URL(request.url);
  const target = new URL(origin);
  target.pathname = pathname;
  target.search = search;
  return new Request(target, {
    method: request.method,
    headers: { accept: "application/json", "x-fxlens-key": key },
    redirect: "manual",
  });
}
