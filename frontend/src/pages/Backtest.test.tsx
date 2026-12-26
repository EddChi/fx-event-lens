import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BacktestGrid, BacktestSummary, Backtest as Result } from "../api";
import Backtest from "./Backtest";
import { PairProvider } from "../pair";

const result: Result = {
  pair: "GBP_USD",
  event: null,
  events: [
    { code: "US_CPI", name: "CPI (headline and core)", currency: "USD" },
    { code: "UK_BOE", name: "BoE Bank Rate decision", currency: "GBP" },
  ],
  rule: { entry: 1, exit: 60, mode: "follow", min_move: 5 },
  trades: [
    { event_code: "US_CPI", release_at_utc: "2026-12-10T13:30:00Z", side: "short", signal: -9.1, entry_price: 1.2995, exit_price: 1.2961, gross: 34.6, net: 34.2, skipped: null },
    { event_code: "US_CPI", release_at_utc: "2026-06-10T12:30:00Z", side: null, signal: 2.1, entry_price: null, exit_price: null, gross: null, net: null, skipped: "move under 5 pips at entry" },
  ], // prettier-ignore
  summary: {
    releases: 2, trades: 1, wins: 1, total_net: 34.2, mean_net: 34.2, median_net: 34.2,
    mean_gross: 34.6, mean_cost: 0.4, best: 34.2, worst: 34.2, t_score: null,
  }, // prettier-ignore
  no_candles: 0,
};

function summary(trades: number, mean: number | null, t: number | null): BacktestSummary {
  return {
    releases: 20, trades, wins: 0, total_net: null, mean_net: mean, median_net: null,
    mean_gross: null, mean_cost: null, best: null, worst: null, t_score: t,
  }; // prettier-ignore
}

const grid: BacktestGrid = {
  pair: "GBP_USD",
  event: null,
  mode: "follow",
  min_move: 5,
  entries: [1, 2, 5, 10],
  exits: [15, 30, 60, 120],
  cells: [1, 2, 5, 10].flatMap((entry) =>
    [15, 30, 60, 120].map((exit) => ({
      entry,
      exit,
      summary:
        entry === 1 && exit === 15
          ? summary(14, 3.2, 1.4)
          : entry === 1 && exit === 30
            ? summary(14, -2.5, -0.9)
            : summary(4, 9.9, 3.1),
    })),
  ),
};

function isGrid(path: string) {
  return path.startsWith("/api/backtest/grid");
}

function mockApi(body: unknown = result) {
  const fetchMock = vi.fn<(path: string) => Promise<Response>>(
    async (path) =>
      new Response(JSON.stringify(isGrid(String(path)) ? grid : body), { status: 200 }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

/** The backtest requests, without the grid ones. */
function backtestCalls(fetchMock: ReturnType<typeof mockApi>): string[] {
  return fetchMock.mock.calls.map(([p]) => String(p)).filter((p) => !isGrid(p));
}

function renderPage(path = "/backtest") {
  render(
    <PairProvider>
      <MemoryRouter initialEntries={[path]}>
        <Backtest />
      </MemoryRouter>
    </PairProvider>,
  );
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
});

describe("Backtest", () => {
  it("asks the API with the default rule and shows trades and the summary", async () => {
    const fetchMock = mockApi();
    renderPage();
    expect(await screen.findByText("Sell")).toBeTruthy();
    expect(backtestCalls(fetchMock)[0]).toBe(
      "/api/backtest?pair=GBP_USD&mode=follow&entry=1&exit=60&min_move=5",
    );
    expect(screen.getByText("No trade")).toBeTruthy();
    expect(screen.getByText("move under 5 pips at entry")).toBeTruthy();
    const won = screen.getByText("Won").closest("div")!;
    expect(within(won).getByText("(100%)")).toBeTruthy();
    expect(screen.getByText("Too few trades to tell.")).toBeTruthy();
  });

  it("changes the rule and the event through the address", async () => {
    const fetchMock = mockApi();
    renderPage();
    await screen.findByText("Sell");
    fireEvent.click(screen.getByRole("button", { name: "Fade" }));
    fireEvent.change(screen.getByLabelText("Event"), { target: { value: "US_CPI" } });
    await waitFor(() =>
      expect(backtestCalls(fetchMock)).toContain(
        "/api/backtest?pair=GBP_USD&mode=fade&entry=1&exit=60&min_move=5&event=US_CPI",
      ),
    );
  });

  it("drops an event chosen for the other pair", async () => {
    const fetchMock = mockApi();
    renderPage("/backtest?pair=EUR_USD&event=UK_BOE");
    await screen.findByText("Sell");
    expect(fetchMock.mock.calls.map(([p]) => String(p)).join(" ")).not.toContain("event=");
  });

  it("says when there is nothing to test", async () => {
    mockApi({ ...result, trades: [] });
    renderPage();
    expect(await screen.findByText(/No finished releases with stored prices/)).toBeTruthy();
  });

  it("saves the chosen rule for paper trading", async () => {
    const fetchMock = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>(
      async (path) =>
        new Response(
          JSON.stringify(
            String(path).startsWith("/api/paper")
              ? { created: true, rule: {} }
              : isGrid(String(path))
                ? grid
                : result,
          ),
          { status: String(path).startsWith("/api/paper") ? 201 : 200 },
        ),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage("/backtest?pair=GBP_USD&event=US_CPI&mode=fade&exit=30");
    await screen.findByText("Sell");
    fireEvent.click(screen.getByRole("button", { name: "Paper trade this rule" }));
    expect(await screen.findByText(/Saved. It counts from the next release./)).toBeTruthy();
    const post = fetchMock.mock.calls.find(([p]) => p === "/api/paper/rules")!;
    expect(post[1]?.method).toBe("POST");
    expect(JSON.parse(String(post[1]?.body))).toEqual({
      event: "US_CPI", pair: "GBP_USD", mode: "fade", entry: 1, exit: 30, min_move: 5,
    }); // prettier-ignore
    expect(screen.getByRole("link", { name: "See paper trading" })).toBeTruthy();
  });

  it("needs one event to paper trade", async () => {
    mockApi();
    renderPage();
    await screen.findByText("Sell");
    const button = screen.getByRole("button", { name: "Paper trade this rule" });
    expect((button as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/Pick one event/)).toBeTruthy();
  });

  it("always buys USD, entering before the release if asked", async () => {
    const fetchMock = mockApi();
    renderPage("/backtest?pair=GBP_USD&mode=buy_usd");
    await screen.findByText("Sell");
    expect(backtestCalls(fetchMock)[0]).toBe(
      "/api/backtest?pair=GBP_USD&mode=buy_usd&entry=-1&exit=60&min_move=5",
    );
    expect(screen.getByRole("button", { name: "T-1" })).toBeTruthy();
    expect(screen.queryByText("Only if the move is at least")).toBeNull();
    expect(screen.getByText(/Buy USD \(sell GBP\/USD\) 1 min before the release/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "T" }));
    await waitFor(() =>
      expect(backtestCalls(fetchMock)).toContain(
        "/api/backtest?pair=GBP_USD&mode=buy_usd&entry=0&exit=60&min_move=5",
      ),
    );
  });
  it("shows the grid for the page's entry and exit times, and a cell picks them", async () => {
    const fetchMock = mockApi();
    renderPage("/backtest?pair=GBP_USD&event=US_CPI");
    await screen.findByText("Sell");
    const grids = fetchMock.mock.calls.map(([p]) => String(p)).filter(isGrid);
    expect(grids[0]).toBe(
      "/api/backtest/grid?pair=GBP_USD&mode=follow&min_move=5&event=US_CPI" +
        "&entry=1&entry=2&entry=5&entry=10&exit=15&exit=30&exit=60&exit=120",
    );
    const picked = await screen.findByRole("button", {
      name: "Enter T+1, exit T+60: average +9.9 pips, 4 trades, t 3.1, too few to judge",
    });
    expect(picked.getAttribute("aria-pressed")).toBe("true");
    const good = screen.getByRole("button", {
      name: "Enter T+1, exit T+15: average +3.2 pips, 14 trades, t 1.4",
    });
    expect(good.closest("td")!.className).toMatch(/up/);
    expect(picked.closest("td")!.className).not.toMatch(/up|down/); // few trades: no tint
    fireEvent.click(good);
    await waitFor(() =>
      expect(backtestCalls(fetchMock)).toContain(
        "/api/backtest?pair=GBP_USD&mode=follow&entry=1&exit=15&min_move=5&event=US_CPI",
      ),
    );
    // Picking a cell does not ask for the grid again.
    expect(fetchMock.mock.calls.map(([p]) => String(p)).filter(isGrid)).toHaveLength(1);
  });

  it("warns when a good t-score rests on few trades", async () => {
    mockApi({ ...result, summary: { ...result.summary, trades: 5, t_score: 3.11 } });
    renderPage();
    expect(await screen.findByText(/Only 5 trades, too few to judge/)).toBeTruthy();
  });

  it("adds up the trades and lists the newest 25 until asked for all", async () => {
    const trades = Array.from({ length: 30 }, (_, i) => ({
      ...result.trades[0],
      release_at_utc: new Date(Date.UTC(2026, 10, 30 - i, 13, 30)).toISOString(),
      net: i === 0 ? -5 : 2,
    }));
    mockApi({ ...result, trades, summary: { ...result.summary, trades: 30, mean_net: 1.8 } });
    renderPage();
    expect(
      await screen.findByRole("img", {
        name: "Running total of 30 trades after the spread, ending at +53.0 pips",
      }),
    ).toBeTruthy();
    expect(screen.getAllByText("Sell")).toHaveLength(25);
    fireEvent.click(screen.getByRole("button", { name: "Show all 30" }));
    expect(screen.getAllByText("Sell")).toHaveLength(30);
  });

  it("keeps the last result on the page while the next one loads", async () => {
    mockApi();
    renderPage();
    await screen.findByText("Sell");
    vi.stubGlobal("fetch", () => new Promise(() => {})); // never answers
    fireEvent.click(screen.getByRole("button", { name: "Fade" }));
    expect(screen.getByText("Sell")).toBeTruthy();
    expect(screen.getByRole("option", { name: "CPI (headline and core) (USD)" })).toBeTruthy();
  });

  it("says so when every release was skipped", async () => {
    mockApi({
      ...result,
      trades: [result.trades[1]],
      summary: { ...summary(0, null, null), releases: 1 },
    });
    renderPage();
    expect(await screen.findByText(/No trades: every release was skipped/)).toBeTruthy();
    expect(screen.queryByText("Won")).toBeNull();
    expect(screen.getByText("No trade")).toBeTruthy();
  });
});
