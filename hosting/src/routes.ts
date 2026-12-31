// Where a signed-in request goes: the API, the built frontend, or nowhere.

export type Route = "api" | "assets" | "not-allowed";

// The only changes the site can make: saving, stopping and deleting paper trading rules
// (spec section 28), saving and deleting price alerts (section 38), and importing and deleting
// Eddy's own Coinbase trades (section 40). The alerts job is not here: only the timer calls it,
// straight at the API.
const WRITES: [method: string, path: RegExp][] = [
  ["POST", /^\/api\/paper\/rules$/],
  ["POST", /^\/api\/paper\/rules\/\d+\/stop$/],
  ["DELETE", /^\/api\/paper\/rules\/\d+$/],
  ["POST", /^\/api\/price-alerts$/],
  ["DELETE", /^\/api\/price-alerts\/\d+$/],
  ["POST", /^\/api\/trades\/import$/],
  ["DELETE", /^\/api\/trades$/],
];

export function isRead(method: string): boolean {
  return method === "GET" || method === "HEAD";
}

export function route(method: string, pathname: string): Route {
  const isApi = pathname === "/api" || pathname.startsWith("/api/");
  if (!isApi) return "assets";
  if (isRead(method)) return "api";
  return WRITES.some(([m, path]) => m === method && path.test(pathname)) ? "api" : "not-allowed";
}

/** A change must come from a page of this site. Browsers send Origin with every POST and
 * DELETE, so another site cannot use a signed-in browser to change the rules or alerts. */
export function fromThisSite(request: Request): boolean {
  return request.headers.get("origin") === new URL(request.url).origin;
}
