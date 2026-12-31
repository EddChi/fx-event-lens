// The hosted copy: checks the sign-in, serves the built frontend, and passes /api to the
// FastAPI host. See docs/hosting.md and spec section 27.

import { refusal, type AccessSettings } from "./access";
import { apiRequest, type ApiSettings } from "./proxy";
import { fromThisSite, isRead, route } from "./routes";

interface Env extends AccessSettings, ApiSettings {
  ASSETS: Fetcher;
}

function problem(status: number, detail: string): Response {
  return Response.json({ detail }, { status, headers: { "cache-control": "no-store" } });
}

export default {
  async fetch(request, env) {
    const reason = await refusal(request, env);
    if (reason) return problem(403, reason);

    switch (route(request.method, new URL(request.url).pathname)) {
      case "assets":
        return env.ASSETS.fetch(request);
      case "not-allowed":
        return problem(
          403,
          "The site can only change paper trading rules, price alerts and imported trades.",
        );
      case "api": {
        if (!isRead(request.method) && !fromThisSite(request)) {
          return problem(403, "Changes are only accepted from this site's own pages.");
        }
        const onward = await apiRequest(request, env);
        if (!onward) return problem(503, "The API address or key is not set. See docs/hosting.md.");
        const answer = await fetch(onward);
        return new Response(answer.body, {
          status: answer.status,
          headers: {
            "content-type": answer.headers.get("content-type") ?? "application/json",
            "cache-control": "no-store",
          },
        });
      }
    }
  },
} satisfies ExportedHandler<Env>;
