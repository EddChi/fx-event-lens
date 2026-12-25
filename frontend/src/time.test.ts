import { describe, expect, it } from "vitest";
import { relativeDay, timeLeft, ukDay, ukTime } from "./time";

describe("UK time", () => {
  it("shows GMT in winter", () => {
    expect(ukTime("2026-12-17T12:00:00Z")).toBe("12:00");
    expect(ukDay("2026-12-17T12:00:00Z")).toBe("Thu 17 Dec");
  });

  it("shows BST in summer", () => {
    expect(ukTime("2026-07-14T12:30:00Z")).toBe("13:30");
  });
});

describe("relativeDay", () => {
  // 23:30 UTC on 30 June is already 1 July in the UK (BST).
  const now = new Date("2026-06-30T23:30:00Z");
  it.each([
    ["2026-07-01T11:00:00Z", "Today"],
    ["2026-07-02T06:00:00Z", "Tomorrow"],
    ["2026-07-04T06:00:00Z", "In 3 days"],
  ])("%s is %s", (iso, expected) => {
    expect(relativeDay(iso, now)).toBe(expected);
  });
});

describe("timeLeft", () => {
  const now = new Date("2026-12-14T12:00:00Z");
  it.each([
    ["2026-12-17T15:48:12Z", "3d 3h 48m"],
    ["2026-12-14T13:30:05Z", "1h 30m 5s"],
    ["2026-12-14T11:59:00Z", "0h 0m 0s"],
  ])("%s gives %s", (iso, expected) => {
    expect(
      timeLeft(iso, now)
        .map(([value, unit]) => `${value}${unit}`)
        .join(" "),
    ).toBe(expected);
  });
});
