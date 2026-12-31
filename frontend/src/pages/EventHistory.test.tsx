import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  EventExpect,
  EventHistory as History,
  EventPaths,
  PastRelease,
  SurpriseStudy,
} from "../api";
import EventHistory from "./EventHistory";
import PairSwitch from "../components/PairSwitch";
import { PairProvider } from "../pair";

vi.mock("../components/CandleChart", () => ({
  default: () => <div data-testid="chart" />,
}));

function release(id: number, iso: string, t60: number | null): PastRelease {
  return {
    occurrence_id: id,
    release_at_utc: iso,
    actual: 0.3,
    actual_published: 0.3,
    surprise: null,
    forecast: null,
    previous: 0.2,
    unit: "% m/m",
    shared_with: [],
    metrics:
      t60 === null
        ? null
        : {
            instrument: "GBP_USD",
            pips_t1: -9.1,
            pips_t5: -14.7,
            pips_t15: -14.4,
            pips_t60: t60,
            max_up_60: 19.3,
            max_down_60: -44.7,
            range_60: 64,
            null_reason: null,
            computed_at: "2026-12-14T14:00:00Z",
          },
  };
}

const history: History = {
  code: "US_CPI",
  name: "CPI (headline and core)",
  currency: "USD",
  impact: "high",
  release_time_local: "08:30:00",
  release_tz: "America/New_York",
  time_verified: true,
  total: 3,
  oldest_at_utc: "2026-10-14T12:30:00Z",
  has_source: true,
  releases: [
    release(7, "2026-12-10T13:30:00Z", -43.7),
    release(6, "2026-11-10T13:30:00Z", 20.3),
    release(5, "2026-10-14T12:30:00Z", null),
  ],
};

const paths: EventPaths = {
  code: "US_CPI",
  pair: "GBP_USD",
  first_minute: 0,
  releases: [
    { occurrence_id: 7, release_at_utc: "2026-12-10T13:30:00Z", moves: [0, -43.7] },
    { occurrence_id: 6, release_at_utc: "2026-11-10T13:30:00Z", moves: [0, 20.3] },
  ],
};

const group = {
  name: "Every surprise",
  releases: 71,
  right_t1: 61,
  moved_t1: 71,
  right_t60: 52,
  moved_t60: 71,
  trades: [
    { exit: 15, mean_net: 2.1, t_score: 0.86 },
    { exit: 60, mean_net: -4.6, t_score: -3.48 },
  ],
};
const study: SurpriseStudy = {
  code: "US_CPI",
  pair: "GBP_USD",
  releases: 118,
  no_surprise: 47,
  groups: [
    group,
    { ...group, name: "Larger half of the surprises" }, // the same releases, so not repeated
    { ...group, name: "Older half of the releases", releases: 35 },
  ],
};
const expected: EventExpect = {
  code: "US_CPI",
  pair: "GBP_USD",
  name: "CPI (headline and core)",
  currency: "USD",
  releases: 3,
  since: "2026-10-14T12:30:00Z",
  recent: null,
  all_years: { releases: 3, typical: 32, most: 44 },
  shared: 0,
  stands_out: { hits: 2, of: 3, verdict: "few" },
  up_t60: { hits: 1, of: 3, verdict: "few" },
  surprises: null,
};
let stored = history;

const fetchMock = vi.fn(async (path: string) => {
  if (path.startsWith("/api/events/US_CPI/surprises")) return json(study);
  if (path.startsWith("/api/events/US_CPI/history")) return json(stored);
  if (path.startsWith("/api/events/US_CPI/paths")) return json(paths);
  if (path.startsWith("/api/events/US_CPI/expect")) return json(expected);
  if (path.startsWith("/api/events/UK_BOE/history"))
    return json({ ...history, code: "UK_BOE", name: "BoE Bank Rate decision", currency: "GBP" });
  const m = path.match(/^\/api\/occurrences\/(\d+)\/window/);
  if (m) {
    const candles =
      m[1] === "5"
        ? []
        : [{ ts_utc: "2026-12-10T13:29:00Z", o: 1, h: 1, l: 1, c: 1, bid_c: null, ask_c: null, volume: 1, complete: true }]; // prettier-ignore
    return json({ occurrence_id: Number(m[1]), event_code: "US_CPI", release_at_utc: "2026-12-10T13:30:00Z", instrument: "GBP_USD", granularity: "M1", candles }); // prettier-ignore
  }
  return new Response("not found", { status: 404 });
});

function json(body: unknown) {
  return new Response(JSON.stringify(body), { status: 200 });
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
  fetchMock.mockClear();
  stored = history;
});

function renderPage(code = "US_CPI") {
  vi.stubGlobal("fetch", fetchMock);
  render(
    <PairProvider>
      <MemoryRouter initialEntries={[`/events/${code}`]}>
        <PairSwitch />
        <Routes>
          <Route path="/events/:code" element={<EventHistory />} />
        </Routes>
      </MemoryRouter>
    </PairProvider>,
  );
}

describe("Event History", () => {
  it("shows the summary, the release table and a chart per release", async () => {
    renderPage();
    expect(
      await screen.findByRole("heading", { level: 1, name: "CPI (headline and core)" }),
    ).toBeTruthy();
    const after60 = screen.getByText("After 60 min").closest("tr")!;
    // two releases with metrics: average -11.7, size 32.0, one up and one down
    expect(within(after60).getAllByText("-11.7").length).toBe(2); // average and median
    expect(within(after60).getByText("32.0")).toBeTruthy();
    expect(within(after60).getByText("1 / 1")).toBeTruthy();
    const by60 = screen.getByRole("row", { name: /^By 60 min/ });
    expect(within(by60).getByText("2")).toBeTruthy(); // clear first moves
    expect(within(by60).getAllByText("1 (50%)").length).toBe(2); // kept going, reversed
    expect(screen.getByText("Kept going", { selector: "td" })).toBeTruthy();
    expect(screen.getByText("Reversed", { selector: "td" })).toBeTruthy();
    const link = screen.getAllByRole("link", { name: "Thu 10 Dec 2026, 13:30" })[0];
    expect(link.getAttribute("href")).toBe("/occurrences/7");
    expect((await screen.findAllByTestId("chart")).length).toBe(2);
    expect(await screen.findByText("No candles stored.")).toBeTruthy();
    expect(screen.getByText("08:30 in New York")).toBeTruthy();
    expect(
      await screen.findByRole("heading", { name: "GBP/USD rose after 1 and fell after 1" }),
    ).toBeTruthy();
    // Sizes after 60 minutes are 43.7 and 20.3, so the median is 32.
    expect(screen.getByText("32.0", { selector: "strong" })).toBeTruthy();
    expect(document.title).toBe("CPI history | FX Event Lens");
    expect(screen.getAllByRole("heading", { level: 2 }).map((h) => h.textContent)).toContain(
      "What to expect",
    );
    expect(await screen.findByText(/From 3 past releases, the first in 2026/)).toBeTruthy();
  });

  it("asks for more releases", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Last 16" }));
    await screen.findByRole("heading", { level: 1, name: "CPI (headline and core)" });
    expect(
      fetchMock.mock.calls.some(([p]) => String(p).endsWith("history?limit=16&pair=GBP_USD")),
    ).toBe(true);
    await vi.waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([p]) => String(p).endsWith("paths?limit=16&pair=GBP_USD")),
      ).toBe(true),
    );
  });

  it("says beside each release whether the figure beat its forecast, where there is one", async () => {
    const [newest, ...rest] = history.releases;
    stored = { ...history, releases: [{ ...newest, forecast: 0.4, surprise: -0.1 }, ...rest] };
    renderPage();
    const table = within(await screen.findByRole("region", { name: "Past releases" }));
    expect(table.getByRole("columnheader", { name: "Against forecast" })).toBeTruthy();
    expect(table.getAllByText("Missed")).toHaveLength(1);
    // On its small chart as well.
    expect(screen.getAllByText("Missed")).toHaveLength(2);
    cleanup();

    stored = history;
    renderPage();
    await screen.findByRole("region", { name: "Past releases" });
    expect(screen.queryByText("Against forecast")).toBeNull();
  });

  it("goes back to the first release, with the surprise study", async () => {
    const long = Array.from({ length: 30 }, (_, i) => release(100 + i, "2020-03-11T12:30:00Z", 5));
    stored = { ...history, total: 30, oldest_at_utc: "2017-01-18T13:30:00Z", releases: long };
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Since 2017" }));
    expect(await screen.findByText("61 of 71")).toBeTruthy();
    expect(screen.getAllByText("could be luck").length).toBe(2);
    expect(screen.getAllByText("steady loss").length).toBe(2);
    expect(screen.queryByText("Larger half of the surprises")).toBeNull();
    const calls = fetchMock.mock.calls.map(([p]) => String(p));
    expect(calls.some((p) => p.includes("history?limit=1000&"))).toBe(true);
    expect(calls.some((p) => p.includes("paths?limit=24&"))).toBe(true); // 120 lines say nothing
    const charts = () => new Set(fetchMock.mock.calls.map(([p]) => String(p)).filter((p) => p.includes("/window?"))).size; // prettier-ignore
    await vi.waitFor(() => expect(charts()).toBe(24));
    fireEvent.click(screen.getByRole("button", { name: "Show the last 6" }));
    await vi.waitFor(() => expect(charts()).toBe(30));
  });

  it("offers no longer view when there is nothing older", async () => {
    renderPage();
    await screen.findByRole("heading", { level: 1, name: "CPI (headline and core)" });
    expect(screen.queryByRole("button", { name: /^Since/ })).toBeNull();
  });

  it("switches pair, asks the API for it and remembers the choice", async () => {
    renderPage();
    await screen.findByRole("heading", { level: 1, name: "CPI (headline and core)" });
    fireEvent.click(screen.getByRole("button", { name: "EUR/USD" }));
    await screen.findByText(/Moves in pips for EUR\/USD/);
    // The small charts ask for their prices a moment after the page text changes.
    await vi.waitFor(() => {
      const calls = fetchMock.mock.calls.map(([p]) => String(p));
      expect(calls.some((p) => p.endsWith("history?limit=8&pair=EUR_USD"))).toBe(true);
      expect(calls.some((p) => p.includes("/window?") && p.endsWith("&pair=EUR_USD"))).toBe(true);
    });
    expect(window.localStorage.getItem("fxlens.pair")).toBe("EUR_USD");
  });

  it("explains that EUR/USD does not follow UK events", async () => {
    window.localStorage.setItem("fxlens.pair", "EUR_USD");
    renderPage("UK_BOE");
    expect(await screen.findByText(/EUR\/USD only follows EUR and USD events/)).toBeTruthy();
    expect(screen.queryByText("Price around each release")).toBeNull();
  });
});
