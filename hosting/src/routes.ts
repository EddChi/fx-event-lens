// Where a signed-in request goes: the API, the built frontend, or nowhere.

export type Route = "api" | "assets" | "read-only";

export function route(method: string, pathname: string): Route {
  const isApi = pathname === "/api" || pathname.startsWith("/api/");
  if (!isApi) return "assets";
  // Paper trading rules belong to the computer that runs the alerts (spec section 25).
  // One saved here would never be announced, so the hosted copy does not accept changes.
  return method === "GET" || method === "HEAD" ? "api" : "read-only";
}
