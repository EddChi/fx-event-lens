import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, onTestFinished, vi } from "vitest";
import type {
  EventExpect,
  EventPaths,
  EventSummary,
  Health,
  NewsItem,
  UpcomingEvent,
} from "../api";
import ThisWeek from "./ThisWeek";
import { PairProvider } from "../pair";

const events: UpcomingEvent[] = [
  {
    release_at_utc: "2026-12-17T12:00:00Z",
    currency: "GBP",
    title: "Official Bank Rate",
    impact: "high",
    forecast: "4.25%",
    previous: "4.00%",
    event_code: "UK_BOE",
    occurrence_id: 40,
    source: "forexfactory",
  },
];
const news: NewsItem[] = [
  {
    id: "1",
    published_at_utc: "2026-12-14T09:15:00Z",
    headline: "Sterling slips before Bank of England",
    summary: null,
    source: "Wire",
    url: "https://example.com/a",
    category: "forex",
    region: "UK",
    sentiment: "negative",
    sentiment_score: 0.91,
  },
];
const health: Health = {
  database: "ok",
  last_runs: [{ command: "ingest calendar", finished_at: "2026-12-14T13:14:00Z", summary: "" }],
};

const summaries: EventSummary[] = [
  {
    code: "UK_BOE",
    name: "BoE Bank Rate decision",
    currency: "GBP",
    impact: "high",
    releases: 3,
    last_release_at_utc: "2026-11-05T12:00:00Z",
    reactions: 3,
    median_size_t60: 29.4,
    median_range_60: 53.2,
  },
];
const paths: EventPaths = {
  code: "UK_BOE",
  pair: "GBP_USD",
  first_minute: -1,
  releases: [
    { occurrence_id: 3, release_at_utc: "2026-11-05T12:00:00Z", moves: [0, 0, 8, 30] },
    { occurrence_id: 2, release_at_utc: "2026-09-17T11:00:00Z", moves: [1, 0, null, -12] },
    { occurrence_id: 1, release_at_utc: "2026-07-30T11:00:00Z", moves: [0, 0, -5, -40] },
  ],
};

const expected: EventExpect = {
  code: "UK_BOE",
  pair: "GBP_USD",
  name: "BoE Bank Rate decision",
  currency: "GBP",
  releases: 3,
  since: "2026-07-30T11:00:00Z",
  recent: null,
  all_years: { releases: 3, typical: 30, most: 40 },
  shared: 0,
  stands_out: { hits: 2, of: 3, verdict: "few" },
  up_t60: { hits: 1, of: 3, verdict: "few" },
  surprises: null,
};

/** The table of upcoming events. The band above it names the next one too. */
async function eventTable() {
  return within(await screen.findByRole("table", { name: /Upcoming events/ }));
}

function mockApi(given: Record<string, unknown>) {
  const responses = { "/api/events/UK_BOE/expect": expected, ...given };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => {
      // The longest match, so "/api/events" does not answer for "/api/events/upcoming".
      const key = Object.keys(responses)
        .filter((k) => path.startsWith(k))
        .sort((a, b) => b.length - a.length)[0];
      if (!key) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(responses[key as keyof typeof responses]), {
        status: 200,
      });
    }),
  );
}

function renderPage() {
  render(
    <PairProvider>
      <MemoryRouter>
        <ThisWeek />
      </MemoryRouter>
    </PairProvider>,
  );
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
});

describe("This Week", () => {
  it("lists events in UK time and headlines", async () => {
    mockApi({ "/api/events/upcoming": events, "/api/news": news, "/api/health": health });
    renderPage();
    const table = await eventTable();
    expect(table.getByText("Official Bank Rate")).toBeTruthy();
    expect(table.getByRole("rowheader", { name: /^Thu 17 Dec/ })).toBeTruthy();
    expect(table.getByText("12:00")).toBeTruthy();
    expect(table.getByText("4.25%")).toBeTruthy();
    expect(
      screen.getByRole("link", { name: "History of Official Bank Rate" }).getAttribute("href"),
    ).toBe("/events/UK_BOE");
    const link = await screen.findByRole("link", {
      name: /Sterling slips before Bank of England/,
    });
    expect(link.getAttribute("href")).toBe("https://example.com/a");
    const tag = screen.getByText("UK, negative");
    expect(tag.getAttribute("title")).toBe(
      "FinBERT: negative (91%). The tone of the headline, not a trade signal.",
    );
    expect(await screen.findByText("Calendar fetched Mon 14 Dec 13:14.")).toBeTruthy();
  });

  it("follows the chosen pair: USD and EUR events and headlines for EUR/USD", async () => {
    window.localStorage.setItem("fxlens.pair", "EUR_USD");
    mockApi({ "/api/events/upcoming": [], "/api/news": [], "/api/health": health });
    renderPage();
    expect(await screen.findByText(/USD and EUR events, in UK time/)).toBeTruthy();
    expect(screen.getByText(/mentioning USD or EUR/)).toBeTruthy();
    const calls = vi.mocked(fetch).mock.calls.map(([p]) => String(p));
    expect(calls).toContain("/api/events/upcoming?days=7&ccy=USD,EUR&impact=high");
    expect(calls).toContain("/api/news?ccy=USD,EUR&hours=24&limit=50");
  });

  it("looks back 3 days for headlines when the last 24 hours have none", async () => {
    mockApi({
      "/api/events/upcoming": events,
      "/api/news": [],
      "/api/news?ccy=USD,GBP&hours=72": news,
      "/api/health": health,
    });
    renderPage();
    expect(
      await screen.findByText(/Last 3 days, mentioning USD or GBP. None in the last 24 hours/),
    ).toBeTruthy();
    expect(await screen.findByText("Mon 14 Dec, 09:15")).toBeTruthy();
  });

  it("says so when there are no headlines at all, without asking for 3 days otherwise", async () => {
    mockApi({ "/api/events/upcoming": events, "/api/news": [], "/api/health": health });
    renderPage();
    expect(
      await screen.findByText(/No headlines mention USD or GBP in the last 3 days/),
    ).toBeTruthy();
    cleanup();
    mockApi({ "/api/events/upcoming": events, "/api/news": news, "/api/health": health });
    renderPage();
    await screen.findByText("Sterling slips before Bank of England");
    expect(vi.mocked(fetch).mock.calls.some(([p]) => String(p).includes("hours=72"))).toBe(false);
  });

  it("lists the next weeks' official dates when this week has no events left", async () => {
    const payrolls: UpcomingEvent = {
      release_at_utc: "2027-01-08T13:30:00Z",
      currency: "USD",
      title: "Non-Farm Payrolls",
      impact: "high",
      forecast: null,
      previous: null,
      event_code: "US_NFP",
      occurrence_id: null,
      source: "fred",
    };
    mockApi({
      "/api/events/upcoming": [],
      "/api/events/scheduled": [payrolls],
      "/api/news": [],
      "/api/health": health,
    });
    renderPage();
    const table = await eventTable();
    expect(table.getByText("Non-Farm Payrolls")).toBeTruthy();
    expect(screen.getByText(/No high-impact events left this week/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Coming up in the next 5 weeks" })).toBeTruthy();
    expect(screen.getByRole("rowheader", { name: /^Fri 8 Jan/ })).toBeTruthy();
    expect(vi.mocked(fetch).mock.calls.map(([p]) => String(p))).toContain(
      "/api/events/scheduled?days=35&ccy=USD,GBP&impact=high",
    );
  });

  it("draws the next tracked release when the next one has no past moves", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-14T09:00:00Z"));
    onTestFinished(() => void vi.useRealTimers());
    const minutes: UpcomingEvent = {
      ...events[0],
      release_at_utc: "2026-12-16T19:00:00Z",
      currency: "USD",
      title: "FOMC Meeting Minutes",
      event_code: null,
      forecast: null,
      previous: null,
    };
    const rest = { "/api/events/UK_BOE/paths": paths, "/api/events": summaries, "/api/news": news };
    const asked = () => vi.mocked(fetch).mock.calls.some(([p]) => String(p).includes("/scheduled"));

    // Later in the same week: no need for the official dates.
    mockApi({ ...rest, "/api/events/upcoming": [minutes, ...events], "/api/health": health });
    renderPage();
    expect(await screen.findByRole("heading", { level: 1, name: minutes.title })).toBeTruthy();
    expect(
      await screen.findByText(/^BoE Bank Rate decision, typical move in the first hour/),
    ).toBeTruthy();
    expect(screen.getByText(/does not track FOMC Meeting Minutes/).textContent).toContain(
      "BoE Bank Rate decision, Thu 17 Dec, 12:00.",
    );
    expect(asked()).toBe(false);
    cleanup();

    // Not this week: it comes from the official dates, and the list stays the week's own.
    mockApi({
      ...rest,
      "/api/events/upcoming": [minutes],
      "/api/events/scheduled": events,
      "/api/health": health,
    });
    renderPage();
    expect(
      await screen.findByText(/^BoE Bank Rate decision, typical move in the first hour/),
    ).toBeTruthy();
    const table = await eventTable();
    expect(table.queryByText("Official Bank Rate")).toBeNull();
    expect(table.queryByText("Typical move")).toBeNull();
    expect(asked()).toBe(true);
  });

  it("does not ask for later dates while this week has events", async () => {
    mockApi({ "/api/events/upcoming": events, "/api/news": news, "/api/health": health });
    renderPage();
    await eventTable();
    const calls = vi.mocked(fetch).mock.calls.map(([p]) => String(p));
    expect(calls.some((p) => p.startsWith("/api/events/scheduled"))).toBe(false);
  });

  it("asks for the update command when no dates are stored", async () => {
    mockApi({
      "/api/events/upcoming": [],
      "/api/events/scheduled": [],
      "/api/news": [],
      "/api/health": health,
    });
    renderPage();
    expect(await screen.findByText(/No dates stored yet/)).toBeTruthy();
  });

  it("says when the API is down, and retries", async () => {
    const down = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    vi.stubGlobal("fetch", down);
    renderPage();
    const alerts = await screen.findAllByRole("alert");
    expect(alerts.length).toBe(2); // events and headlines
    expect(alerts[0].textContent).toContain("Could not reach the API. Is `fxlens serve` running?");
    const before = down.mock.calls.length;
    fireEvent.click(within(alerts[0]).getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(down.mock.calls.length).toBeGreaterThan(before));
  });

  it("asks for medium impact too when the filter is switched", async () => {
    mockApi({ "/api/events/upcoming": events, "/api/news": news, "/api/health": health });
    renderPage();
    await eventTable();
    fireEvent.click(screen.getByRole("button", { name: "High + medium" }));
    await waitFor(() =>
      expect(vi.mocked(fetch).mock.calls.map(([p]) => String(p))).toContain(
        "/api/events/upcoming?days=7&ccy=USD,GBP&impact=high,medium",
      ),
    );
  });

  it("marks the next event in words, not only colour", async () => {
    // Fix the clock before the fixture event, so the test does not depend on today's date.
    // Only Date is faked: timers stay real, so findByText still polls.
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-14T09:00:00Z"));
    try {
      mockApi({ "/api/events/upcoming": events, "/api/news": news, "/api/health": health });
      renderPage();
      await eventTable();
      expect(screen.getByText("Next")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows the impact, as a word, only when the list can hold more than one", async () => {
    mockApi({ "/api/events/upcoming": events, "/api/news": news, "/api/health": health });
    renderPage();
    const table = await eventTable();
    expect(table.queryByRole("columnheader", { name: "Impact" })).toBeNull();
    expect(screen.getByText(/High-impact USD and GBP events/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "High + medium" }));
    await waitFor(async () =>
      expect((await eventTable()).getByRole("columnheader", { name: "Impact" })).toBeTruthy(),
    );
    expect((await eventTable()).getByText("high")).toBeTruthy();
  });

  it("opens past releases from a click on the row or its button, but not on the link", async () => {
    mockApi({ "/api/events/upcoming": events, "/api/news": news, "/api/health": health });
    renderPage();
    const table = await eventTable();
    fireEvent.click(table.getByRole("link", { name: "History of Official Bank Rate" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(table.getByText("4.25%"));
    fireEvent.click(await screen.findByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(table.getByRole("button", { name: "Past releases of Official Bank Rate" }));
    expect(await screen.findByRole("dialog", { name: "Official Bank Rate" })).toBeTruthy();
  });

  it("opens with the next release, the time left and how the pair usually moves", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-14T09:00:00Z"));
    try {
      mockApi({
        "/api/events/upcoming": events,
        "/api/events/UK_BOE/paths": paths,
        "/api/events": summaries,
        "/api/news": news,
        "/api/health": health,
      });
      renderPage();
      expect(
        await screen.findByRole("heading", { level: 1, name: "BoE Bank Rate decision" }),
      ).toBeTruthy();
      expect(document.querySelector("time")?.textContent).toBe("3d03h00m");
      // Sizes after the last minute are 30, 12 and 40, so the median is 30.
      expect(
        await screen.findByRole("heading", { name: "Typical move in the first hour: 30 pips" }),
      ).toBeTruthy();
      expect(
        screen.getByText(/Over the last 3 releases, GBP\/USD rose after 1 and fell after 2/),
      ).toBeTruthy();
      expect((await eventTable()).getByText("29 pips")).toBeTruthy();
      expect(
        await screen.findByRole("heading", { name: "What to expect from BoE Bank Rate decision" }),
      ).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("counts rises and falls from the USD side when it is chosen", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-14T09:00:00Z"));
    window.localStorage.setItem("fxlens.flipped", "1");
    try {
      mockApi({
        "/api/events/upcoming": events,
        "/api/events/UK_BOE/paths": paths,
        "/api/events": summaries,
      });
      renderPage();
      expect(
        await screen.findByText(/Over the last 3 releases, USD\/GBP rose after 2 and fell after 1/),
      ).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });
});
