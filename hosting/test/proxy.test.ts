import { expect, it } from "vitest";

import { apiRequest } from "../src/proxy";

const settings = { API_ORIGIN: "https://api.example", FXLENS_API_KEY: "key-1" };

it("keeps the path and query, adds the key and drops everything else", async () => {
  const incoming = new Request("https://site.example/api/events?pair=EUR_USD", {
    headers: { cookie: "CF_Authorization=secret", "cf-access-jwt-assertion": "secret" },
  });
  const onward = (await apiRequest(incoming, settings))!;
  expect(onward.url).toBe("https://api.example/api/events?pair=EUR_USD");
  expect(Object.fromEntries(onward.headers)).toEqual({
    accept: "application/json",
    "x-fxlens-key": "key-1",
  });
});

it("cannot be sent to another host by an odd path", async () => {
  const onward = (await apiRequest(
    new Request("https://site.example//evil.example/api"),
    settings,
  ))!;
  expect(new URL(onward.url).host).toBe("api.example");
});

it("does nothing until both settings are there", async () => {
  const incoming = new Request("https://site.example/api/events");
  expect(await apiRequest(incoming, { ...settings, FXLENS_API_KEY: "" })).toBeNull();
  expect(await apiRequest(incoming, { ...settings, API_ORIGIN: undefined })).toBeNull();
});

it("passes on a change with its JSON body", async () => {
  const incoming = new Request("https://site.example/api/paper/rules", {
    method: "POST",
    headers: { "content-type": "application/json", cookie: "CF_Authorization=secret" },
    body: '{"event":"US_CPI"}',
  });
  const onward = (await apiRequest(incoming, settings))!;
  expect(onward.method).toBe("POST");
  expect(await onward.text()).toBe('{"event":"US_CPI"}');
  expect(onward.headers.get("content-type")).toBe("application/json");
  expect(onward.headers.has("cookie")).toBe(false);
});

it("passes on a change without a body", async () => {
  const incoming = new Request("https://site.example/api/paper/rules/3", { method: "DELETE" });
  const onward = (await apiRequest(incoming, settings))!;
  expect([onward.method, onward.body]).toEqual(["DELETE", null]);
});
