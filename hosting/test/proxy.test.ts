import { expect, it } from "vitest";

import { apiRequest } from "../src/proxy";

const settings = { API_ORIGIN: "https://api.example", FXLENS_API_KEY: "key-1" };

it("keeps the path and query, adds the key and drops everything else", () => {
  const incoming = new Request("https://site.example/api/events?pair=EUR_USD", {
    headers: { cookie: "CF_Authorization=secret", "cf-access-jwt-assertion": "secret" },
  });
  const onward = apiRequest(incoming, settings)!;
  expect(onward.url).toBe("https://api.example/api/events?pair=EUR_USD");
  expect(Object.fromEntries(onward.headers)).toEqual({
    accept: "application/json",
    "x-fxlens-key": "key-1",
  });
});

it("cannot be sent to another host by an odd path", () => {
  const onward = apiRequest(new Request("https://site.example//evil.example/api"), settings)!;
  expect(new URL(onward.url).host).toBe("api.example");
});

it("does nothing until both settings are there", () => {
  const incoming = new Request("https://site.example/api/events");
  expect(apiRequest(incoming, { ...settings, FXLENS_API_KEY: "" })).toBeNull();
  expect(apiRequest(incoming, { ...settings, API_ORIGIN: undefined })).toBeNull();
});
