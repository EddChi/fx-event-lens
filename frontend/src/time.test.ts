import { describe, expect, it } from "vitest";
import { relativeDay, timeLeft, ukDay, ukTime, weekLabel, weeksAhead } from "./time";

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

describe("weeks", () => {
  const tuesday = new Date("2026-12-29T10:00:00Z");
  it.each([
    ["2026-12-27T23:59:00Z", -1], // Sunday
    ["2026-12-28T00:00:00Z", 0], // Monday
    ["2027-01-03T23:59:00Z", 0],
    ["2027-01-04T00:00:00Z", 1],
    ["2027-01-13T13:30:00Z", 2],
  ])("%s is %i weeks ahead", (iso, expected) => {
    expect(weeksAhead(iso, tuesday)).toBe(expected);
  });

  it("starts the week at midnight in the UK, across the clock change", () => {
    // 28 March 2027 is the Sunday the clocks go forward. 23:30 UTC that day is Monday 00:30.
    const before = new Date("2027-03-26T12:00:00Z");
    expect(weeksAhead("2027-03-28T22:30:00Z", before)).toBe(0);
    expect(weeksAhead("2027-03-28T23:30:00Z", before)).toBe(1);
  });

  it("names this week and the next, and gives the others with their year", () => {
    expect([0, 1, 2].map((n) => weekLabel(n, tuesday))).toEqual([
      "This Week: Dec 28 - Jan 3",
      "Next Week: Jan 4 - Jan 10",
      "Jan 11 27 - Jan 17 27",
    ]);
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
