import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { ConvertingNow, EventSummary, UpcomingEvent } from "../api";
import { busyTimes, clock, span } from "../converting";
import { PairProvider } from "../pair";
import Converting from "./Converting";

const NOW = new Date("2026-12-17T09:00:00Z");

function release(at: string, title: string, code: string | null = null): UpcomingEvent {
  return {
    release_at_utc: at,
    currency: "USD",
    title,
    impact: "medium",
    forecast: null,
    previous: null,
    event_code: code,
    occurrence_id: null,
    source: "forexfactory",
  };
}

function summary(code: string, name: string, size: number): EventSummary {
  return {
    code,
    name,
    currency: "USD",
    impact: "high",
    releases: 24,
    last_release_at_utc: null,
    reactions: 24,
    median_size_t60: size,
    median_range_60: size,
  };
}

const tracked = [
  summary("UK_BOE", "BoE Bank Rate decision", 36),
  summary("US_CLAIMS", "Weekly jobless claims", 9.5),
  summary("US_CPI", "CPI (headline and core)", 38),
];
const claims = release("2026-12-17T13:30:00Z", "Unemployment Claims", "US_CLAIMS");
const rate = release("2026-12-17T12:00:00Z", "Official Bank Rate", "UK_BOE");
const votes = release("2026-12-17T12:00:00Z", "MPC Official Bank Rate Votes", "UK_BOE");
const day = {
  until: "2026-12-18T09:00:00Z",
  calendar_until: "2026-12-20T05:00:00Z",
};

function show(answer: ConvertingNow, now = NOW) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(JSON.stringify(answer), { status: 200 })),
  );
  render(
    <PairProvider>
      <Converting tracked={tracked} now={now} />
    </PairProvider>,
  );
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
});

describe("busyTimes", () => {
  it("runs from 10 minutes before to an hour after, and names an event once", () => {
    const [bank, us, ...rest] = busyTimes([claims, rate, votes], tracked);
    expect(rest).toEqual([]);
    expect([clock(bank.start, NOW), clock(bank.end, NOW)]).toEqual(["11:50", "13:00"]);
    expect(bank.releases).toEqual([{ at: rate.release_at_utc, names: ["BoE Bank Rate decision"] }]);
    expect([clock(us.start, NOW), us.pips]).toEqual(["13:20", 9.5]);
    expect(span(us, NOW)).toBe("13:20 to 14:30");
    expect(span(us, new Date("2026-12-16T20:00:00Z"))).toBe("Tomorrow, 13:20 to 14:30");
  });

  it("joins times that overlap and keeps the largest move", () => {
    const cpi = release("2026-12-17T13:30:00Z", "CPI m/m", "US_CPI");
    const speech = release("2026-12-17T14:35:00Z", "FOMC Member Speaks");
    const [busy, ...rest] = busyTimes([claims, cpi, speech], tracked);
    expect(rest).toEqual([]);
    expect(clock(busy.end, NOW)).toBe("15:35");
    expect(busy.pips).toBe(38);
    expect(busy.releases.map((r) => r.names)).toEqual([
      ["Weekly jobless claims", "CPI"],
      ["FOMC Member Speaks"],
    ]);
  });
});

describe("Converting", () => {
  it("says how long it is clear, and works out the swing for the amount", async () => {
    show({ ...day, events: [rate, claims] });
    expect(await screen.findByText("Clear until 11:50")).toBeTruthy();
    expect(screen.getByText("About $0.95 either way")).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Amount in £"), { target: { value: "20000" } });
    expect(screen.getByText("About $19.00 either way")).toBeTruthy();
    expect(window.localStorage.getItem("fxlens.amount")).toBe("20000");
  });

  it("says to wait just before a release and in the hour after it", async () => {
    show({ ...day, events: [claims] }, new Date("2026-12-17T13:21:00Z"));
    expect(await screen.findByText("Wait until 14:30 if you can")).toBeTruthy();
    cleanup();
    show({ ...day, events: [claims] }, new Date("2026-12-17T14:29:00Z"));
    expect(await screen.findByText("Wait until 14:30 if you can")).toBeTruthy();
    cleanup();
    show({ ...day, events: [claims] }, new Date("2026-12-17T14:30:00Z"));
    expect(await screen.findByText("Clear until 09:00 tomorrow")).toBeTruthy();
  });

  it("never says clear past the end of the calendar, or without one", async () => {
    show({ ...day, calendar_until: "2026-12-18T05:00:00Z", events: [] });
    expect(await screen.findByText("Clear until 05:00 tomorrow")).toBeTruthy();
    expect(screen.getByText(/The weekly calendar ends at 05:00 tomorrow/)).toBeTruthy();
    cleanup();
    for (const calendar_until of [null, "2026-12-13T05:00:00Z"]) {
      show({ ...day, calendar_until, events: [] });
      expect(await screen.findByText("Not known right now")).toBeTruthy();
      cleanup();
    }
  });

  it("asks for a reload when the list is old", async () => {
    show({ ...day, events: [] }, new Date("2026-12-17T22:00:00Z"));
    expect(await screen.findByText(/Reload it for the next 24 hours/)).toBeTruthy();
    expect(screen.queryByText(/^Clear/)).toBeNull();
  });
});
