// Passes an API request on to the FastAPI host with the key it asks for.

export interface ApiSettings {
  API_ORIGIN?: string; // https://<project>.vercel.app
  FXLENS_API_KEY?: string;
}

/** Only the path, query and a JSON body go on. Cookies and the sign-in token stay here. */
export async function apiRequest(request: Request, settings: ApiSettings): Promise<Request | null> {
  const { API_ORIGIN: origin, FXLENS_API_KEY: key } = settings;
  if (!origin || !key) return null;
  const { pathname, search } = new URL(request.url);
  const target = new URL(origin);
  target.pathname = pathname;
  target.search = search;
  const headers = new Headers({ accept: "application/json", "x-fxlens-key": key });
  // The bodies are a rule's few settings or one Coinbase export of at most 4 MB, so reading
  // one whole is fine.
  const body = request.body ? await request.text() : undefined;
  const type = request.headers.get("content-type");
  if (body && type) headers.set("content-type", type);
  return new Request(target, {
    method: request.method,
    headers,
    body,
    redirect: "manual",
  });
}
