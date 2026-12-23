import { expect, it } from "vitest";

import { route } from "../src/routes";

it.each([
  ["GET", "/", "assets"],
  ["GET", "/events/US_CPI", "assets"],
  ["GET", "/apix", "assets"],
  ["GET", "/api/health", "api"],
  ["HEAD", "/api/events", "api"],
  ["POST", "/api/paper/rules", "read-only"],
  ["DELETE", "/api/paper/rules/1", "read-only"],
])("%s %s goes to %s", (method, path, expected) => {
  expect(route(method, path)).toBe(expected);
});
