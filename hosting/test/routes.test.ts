import { expect, it } from "vitest";

import { fromThisSite, route } from "../src/routes";

it.each([
  ["GET", "/", "assets"],
  ["GET", "/events/US_CPI", "assets"],
  ["GET", "/apix", "assets"],
  ["GET", "/api/health", "api"],
  ["HEAD", "/api/events", "api"],
  ["POST", "/api/paper/rules", "api"],
  ["POST", "/api/paper/rules/12/stop", "api"],
  ["DELETE", "/api/paper/rules/12", "api"],
  ["POST", "/api/price-alerts", "api"],
  ["DELETE", "/api/price-alerts/12", "api"],
  ["DELETE", "/api/price-alerts", "not-allowed"],
  ["DELETE", "/api/paper/rules", "not-allowed"],
  ["PUT", "/api/paper/rules/12", "not-allowed"],
  ["POST", "/api/paper/rules/12/stop/x", "not-allowed"],
  ["POST", "/api/trades/import", "api"],
  ["DELETE", "/api/trades", "api"],
  ["POST", "/api/trades", "not-allowed"],
  ["POST", "/api/jobs/alerts", "not-allowed"],
  ["POST", "/api/events", "not-allowed"],
])("%s %s goes to %s", (method, path, expected) => {
  expect(route(method, path)).toBe(expected);
});

it.each([
  ["https://site.example", true],
  ["https://evil.example", false],
  ["null", false],
  [null, false],
])("a change from origin %s is allowed: %s", (origin, expected) => {
  const headers = new Headers();
  if (origin) headers.set("origin", origin);
  const request = new Request("https://site.example/api/paper/rules", { method: "POST", headers });
  expect(fromThisSite(request)).toBe(expected);
});
