import { describe, expect, it } from "vitest";
import { countdown, ukDay, ukTime } from "./time";

describe("UK time", () => {
  it("shows GMT in winter", () => {
    expect(ukTime("2026-12-17T12:00:00Z")).toBe("12:00");
    expect(ukDay("2026-12-17T12:00:00Z")).toBe("Thu 17 Dec");
  });

  it("shows BST in summer", () => {
    expect(ukTime("2026-07-14T12:30:00Z")).toBe("13:30");
  });
});

describe("countdown", () => {
  const now = new Date("2026-12-14T12:00:00Z");
  it.each([
    ["2026-12-14T12:00:20Z", "now"],
    ["2026-12-14T12:12:00Z", "in 12m"],
    ["2026-12-14T15:05:00Z", "in 3h 05m"],
    ["2026-12-16T16:00:00Z", "in 2d 4h"],
    ["2026-12-14T11:48:00Z", "12m ago"],
  ])("%s gives %s", (iso, expected) => {
    expect(countdown(iso, now)).toBe(expected);
  });
});
