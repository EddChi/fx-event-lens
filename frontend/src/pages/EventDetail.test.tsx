import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EventHistory, EventPaths, EventSummary, Window } from "../api";
import EventDetail, { Debrief, LatestRelease, newestEvent } from "./EventDetail";

// The real chart needs a canvas, which jsdom does not have.
vi.mock("../components/CandleChart", () => ({
  default: (props: { bars: unknown[]; baseline: number | null }) => (
    <div data-testid="chart">
      {props.bars.length} bars, B {String(props.baseline)}
    </div>
  ),
}));

const win: Window = {
  occurrence_id: 7,
  event_code: "US_CPI",
  release_at_utc: "2026-12-10T13:30:00Z",
  instrument: "GBP_USD",
  granularity: "M1",
  candles: [
    { ts_utc: "2026-12-10T13:29:00Z", o: 1.3025, h: 1.3025, l: 1.3022, c: 1.30239, bid_c: null, ask_c: null, volume: 3, complete: true },
    { ts_utc: "2026-12-10T13:30:00Z", o: 1.3024, h: 1.30432, l: 1.301, c: 1.30148, bid_c: null, ask_c: null, volume: 9, complete: true },
  ],
}; // prettier-ignore

const history: EventHistory = {
  code: "US_CPI",
  name: "CPI (headline and core)",
  currency: "USD",
  impact: "high",
  release_time_local: "08:30:00",
  release_tz: "America/New_York",
  time_verified: true,
  total: 2,
  oldest_at_utc: "2026-11-10T13:30:00Z",
  has_source: true,
  releases: [
    {
      occurrence_id: 7,
      release_at_utc: "2026-12-10T13:30:00Z",
      actual: 0.3,
      actual_published: 0.3,
      surprise: null,
      forecast: null,
      previous: 0.2,
      unit: "% m/m",
      shared_with: ["Retail Sales"],
      metrics: {
        instrument: "GBP_USD",
        pips_t1: -9.1,
        pips_t5: -14.7,
        pips_t15: -14.4,
        pips_t60: -43.7,
        max_up_60: 19.3,
        max_down_60: -44.7,
        range_60: 64,
        null_reason: null,
        computed_at: "2026-12-14T14:00:00Z",
      },
    },
  ],
};

const paths: EventPaths = {
  code: "US_CPI",
  pair: "GBP_USD",
  first_minute: 0,
  releases: [
    { occurrence_id: 9, release_at_utc: "2027-01-13T13:30:00Z", moves: [0, 50] },
    { occurrence_id: 8, release_at_utc: "2027-01-12T13:30:00Z", moves: [0, null] },
    { occurrence_id: 7, release_at_utc: "2026-12-10T13:30:00Z", moves: [0, -43.7] },
    { occurrence_id: 6, release_at_utc: "2026-11-10T13:30:00Z", moves: [0, 20.3] },
  ],
};

const fetchMock = vi.fn(async (path: string) => {
  if (path.startsWith("/api/occurrences/7/window?gran=M1")) return json(win);
  if (path.startsWith("/api/occurrences/7/window"))
    return json({ ...win, granularity: "S5", candles: [] });
  if (path.startsWith("/api/events/US_CPI/history")) return json(history);
  if (path.startsWith("/api/events/US_CPI/paths")) return json(paths);
  return new Response("not found", { status: 404 });
});

function json(body: unknown) {
  return new Response(JSON.stringify(body), { status: 200 });
}

function renderAt(url: string) {
  render(
    <MemoryRouter initialEntries={[url]}>
      <Routes>
        <Route path="/occurrences/:id" element={<EventDetail />} />
        <Route path="/events/:code/latest" element={<LatestRelease />} />
        <Route path="/debrief" element={<Debrief />} />
      </Routes>
    </MemoryRouter>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  fetchMock.mockClear();
});

describe("Event Detail", () => {
  it("shows the chart, baseline and metrics", async () => {
    vi.stubGlobal("fetch", fetchMock);
    renderAt("/occurrences/7");
    expect(
      await screen.findByRole("heading", { level: 1, name: "CPI (headline and core)" }),
    ).toBeTruthy();
    expect(screen.getByText(/Thu 10 Dec 2026, 13:30 UK time/)).toBeTruthy();
    expect(screen.getByTestId("chart").textContent).toBe("2 bars, B 1.30239");
    const reaction = within(await screen.findByRole("table", { name: "Reaction in pips" }));
    expect(reaction.getByText("-43.7")).toBeTruthy();
    expect(reaction.getByText("+19.3")).toBeTruthy();
    expect(reaction.getByText("64.0")).toBeTruthy();
    expect(screen.getByText("pips on GBP/USD after 60 minutes")).toBeTruthy();
    // 50 is bigger, 20.3 is smaller, and the one with no price is left out of the count.
    expect(
      await screen.findByRole("heading", {
        name: "A bigger move than 1 of the 2 other releases shown",
      }),
    ).toBeTruthy();
    expect(screen.getByText("% m/m")).toBeTruthy();
    expect(screen.getByText(/Out in the same minute as Retail Sales, so this move/)).toBeTruthy();
  });

  it("tells you how to fetch candles for another candle size", async () => {
    vi.stubGlobal("fetch", fetchMock);
    renderAt("/occurrences/7");
    fireEvent.click(await screen.findByRole("button", { name: "S5" }));
    expect(
      await screen.findByText("fxlens ingest prices --event US_CPI --granularity S5"),
    ).toBeTruthy();
  });

  it("opens the latest release of an event", async () => {
    vi.stubGlobal("fetch", fetchMock);
    renderAt("/events/US_CPI/latest");
    expect(await screen.findByTestId("chart")).toBeTruthy();
  });
});

describe("Event Detail against the forecast", () => {
  it.each([
    [0.2, 0.1, "Beat the forecast by 0.1%."],
    [0.4, -0.1, "Missed the forecast by 0.1%."],
    [0.3, 0, "Exactly as forecast."],
  ])("says so for a forecast of %s", async (forecast, surprise, words) => {
    const figures = { ...history, releases: [{ ...history.releases[0], forecast, surprise }] };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path: string) =>
        path.startsWith("/api/events/US_CPI/history") ? json(figures) : fetchMock(path),
      ),
    );
    renderAt("/occurrences/7");
    expect(await screen.findByText(words)).toBeTruthy();
  });
});

describe("Event Detail, other releases", () => {
  it("links to the previous release and has no next one for the newest", async () => {
    const older = { ...history.releases[0], occurrence_id: 6, release_at_utc: "2026-11-10T13:30:00Z" }; // prettier-ignore
    const twoReleases = { ...history, releases: [history.releases[0], older] };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path: string) =>
        path.startsWith("/api/events/US_CPI/history") ? json(twoReleases) : fetchMock(path),
      ),
    );
    renderAt("/occurrences/7");
    const prev = await screen.findByRole("link", { name: /^Previous:/ });
    expect(prev.getAttribute("href")).toBe("/occurrences/6");
    expect(screen.queryByRole("link", { name: /^Next:/ })).toBeNull();
  });
});

describe("Debrief", () => {
  /** Releases with these moves after 60 minutes, one a month before December 2026. */
  function others(moves: number[]) {
    return moves.map((pips_t60, i) => ({
      ...history.releases[0],
      occurrence_id: 100 + i,
      release_at_utc: `2026-0${i + 1}-10T13:30:00Z`,
      metrics: { ...history.releases[0].metrics!, pips_t60 },
    }));
  }

  function show(changes: Partial<EventHistory>) {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (path: string) => {
        if (path.startsWith("/api/events/US_CPI/history")) return json({ ...history, ...changes });
        if (path.startsWith("/api/events?"))
          return json([
            { code: "US_NFP", last_release_at_utc: "2026-12-04T13:30:00Z", median_size_t60: 50 },
            { code: "US_CPI", last_release_at_utc: "2026-12-10T13:30:00Z", median_size_t60: 35 },
          ]);
        return fetchMock(path);
      }),
    );
  }

  const row = async (question: string) =>
    (await screen.findByText(question)).parentElement!.textContent;

  it("opens on the release that has just passed, with every answer", async () => {
    // Sizes 10, 20, 30, 40 and 50: the typical one is 30, and 43.7 is 1.46 times that.
    show({ releases: [history.releases[0], ...others([10, -20, 30, -40, 50])] });
    renderAt("/debrief");
    expect(await row("How big was the move?")).toContain(
      "44 pips after 60 minutes, 1.5 times the typical 30 of the 5 other releases since 2025.Bigger than usual",
    );
    expect(await row("Did the first move hold?")).toContain(
      "GBP/USD was at -9.1 pips after 1 minute, -14.7 after 5, -14.4 after 15 and -43.7 after 60.Kept going",
    );
    // 43.7 pips are $0.00437 a pound.
    expect(await row("And for GBP to USDC?")).toMatch(
      /£1,000 converted an hour after the release got \$4\.37 less than just before it.*Better before$/,
    );
    expect(await row("What came out?")).toContain("0.3%, after 0.2% the time before");
  });

  it("does not call a move big or small with fewer than five others", async () => {
    show({ releases: [history.releases[0], ...others([10, 20, 30, 40])] });
    renderAt("/occurrences/7");
    expect(await row("How big was the move?")).toContain("too few other releases");
  });

  it.each([
    [true, "Not in yet"],
    [false, "This site has no source for the result of this event."],
  ])("says when the figure is missing (has a source: %s)", async (has_source, words) => {
    const release = {
      ...history.releases[0],
      release_at_utc: new Date(Date.now() - 60_000).toISOString(),
      actual: null,
      actual_published: null,
      forecast: 0.3,
      metrics: null,
    };
    show({ has_source, releases: [release] });
    renderAt("/occurrences/7");
    expect(await row("What came out?")).toContain(words);
    expect(screen.getByText(/The move is not in yet/)).toBeTruthy();
    expect(screen.queryByText("How big was the move?")).toBeNull();
  });

  it("picks the bigger mover of two events out together, and none when nothing is stored", () => {
    const at = "2026-12-10T13:30:00Z";
    const event = (code: string, last_release_at_utc: string | null, median_size_t60: number) =>
      ({ code, last_release_at_utc, median_size_t60 }) as EventSummary;
    expect(newestEvent([event("A", at, 5), event("B", at, 9), event("C", null, 99)])?.code).toBe("B"); // prettier-ignore
    expect(newestEvent([event("C", null, 99)])).toBeNull();
  });
});
