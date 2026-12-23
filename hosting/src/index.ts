// The hosted copy: checks the sign-in, serves the built frontend, and passes /api to the
// FastAPI host. See docs/hosting.md and spec section 27.

import { refusal, type AccessSettings } from "./access";
import { apiRequest, type ApiSettings } from "./proxy";
import { route } from "./routes";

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
      case "read-only":
        return problem(
          403,
          "The hosted copy is read only. Change paper trading rules on the computer that runs the alerts.",
        );
      case "api": {
        const onward = apiRequest(request, env);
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
