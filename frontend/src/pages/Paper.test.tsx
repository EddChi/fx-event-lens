import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PaperRule } from "../api";
import { PairProvider } from "../pair";
import Paper from "./Paper";

const summary = {
  releases: 2, trades: 1, wins: 1, total_net: 53, mean_net: 53, median_net: 53,
  mean_gross: 54, mean_cost: 1, best: 53, worst: 53, t_score: null,
}; // prettier-ignore

const rule: PaperRule = {
  id: 1,
  event_code: "US_CPI",
  event_name: "CPI (headline and core)",
  pair: "GBP_USD",
  rule: { entry: 1, exit: 60, mode: "fade", min_move: 5 },
  description:
    "CPI (headline and core): fade the move at T+1 (5 pips or more), exit at T+60, GBP/USD",
  created_at: "2026-12-09T12:00:00Z",
  stopped_at: null,
  summary,
  trades: [
    { release_at_utc: "2026-12-10T13:30:00Z", side: "short", signal: 6, entry_price: 1.2994, exit_price: 1.2941, gross: 54, net: 53, skipped: null, message_sent_at: "2026-12-10T14:32:00Z" },
    { release_at_utc: "2026-11-13T13:30:00Z", side: null, signal: 2.1, entry_price: null, exit_price: null, gross: null, net: null, skipped: "move under 5 pips at entry", message_sent_at: null },
  ], // prettier-ignore
};

function mockApi(rules: PaperRule[]) {
  const fetchMock = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>(async (path) =>
    path === "/api/paper/spikes"
      ? new Response("{}", { status: 503 }) // has its own tests
      : new Response(JSON.stringify(rules), { status: 200 }),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function lists(fetchMock: ReturnType<typeof mockApi>): number {
  return fetchMock.mock.calls.filter(([p]) => p === "/api/paper").length;
}

function renderPage() {
  render(
    <PairProvider>
      <MemoryRouter initialEntries={["/paper"]}>
        <Paper />
      </MemoryRouter>
    </PairProvider>,
  );
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  vi.unstubAllGlobals();
});

describe("Paper trading", () => {
  it("shows each rule with its record and trades", async () => {
    mockApi([rule]);
    renderPage();
    expect(await screen.findByRole("link", { name: "CPI (headline and core)" })).toBeTruthy();
    expect(
      screen.getByText(
        /Trade against the direction of the move 1 min after the release, if it is at least 5 pips, and close 60 min/,
      ),
    ).toBeTruthy();
    expect(screen.getByText("Move at T+1")).toBeTruthy();
    expect(screen.getByText("Sell")).toBeTruthy();
    expect(screen.getByText("No trade")).toBeTruthy();
    expect(screen.getByText("move under 5 pips at entry")).toBeTruthy();
    const backtest = screen.getByRole("link", { name: "Backtest" });
    expect(backtest.getAttribute("href")).toBe(
      "/backtest?event=US_CPI&pair=GBP_USD&mode=fade&entry=1&exit=60&min_move=5",
    );
  });

  it("stops a rule after asking", async () => {
    const fetchMock = mockApi([rule]);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, stop" }));
    await waitFor(() =>
      expect(fetchMock.mock.calls.some(([p]) => p === "/api/paper/rules/1/stop")).toBe(true),
    );
    const stop = fetchMock.mock.calls.find(([p]) => p === "/api/paper/rules/1/stop")!;
    expect(stop[1]?.method).toBe("POST");
    await waitFor(() => expect(lists(fetchMock)).toBe(2)); // list reloaded
  });

  it("deletes a stopped rule after asking", async () => {
    const fetchMock = mockApi([{ ...rule, stopped_at: "2026-12-12T09:00:00Z" }]);
    renderPage();
    expect(await screen.findByText("Stopped")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Stop" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.getByText("Delete this rule and its trades for good?")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Yes, delete" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(
          ([p, init]) => p === "/api/paper/rules/1" && init?.method === "DELETE",
        ),
      ).toBe(true),
    );
    await waitFor(() => expect(lists(fetchMock)).toBe(2)); // list reloaded
  });

  it("explains how to add a rule when there are none", async () => {
    mockApi([]);
    renderPage();
    expect(await screen.findByText("No rules yet")).toBeTruthy();
  });

  it("leaves out the move column for an always-buy-USD rule", async () => {
    mockApi([{ ...rule, rule: { entry: -1, exit: 60, mode: "buy_usd", min_move: 0 } }]);
    renderPage();
    expect(
      await screen.findByText(
        /Buy USD \(sell GBP\/USD\) 1 min before the release, whatever happens/,
      ),
    ).toBeTruthy();
    expect(screen.queryByText(/Move at/)).toBeNull();
  });

  it("adds up the trades of every rule in time order", async () => {
    const other = {
      ...rule,
      id: 2,
      event_name: "UK CPI",
      trades: [{ ...rule.trades[0], release_at_utc: "2026-11-18T07:00:00Z", net: -20.5 }],
    };
    mockApi([rule, other]);
    renderPage();
    expect(
      await screen.findByRole("img", {
        name: "Running total of 2 trades after the spread, ending at +32.5 pips",
      }),
    ).toBeTruthy();
    expect(screen.getByText("2 of 2")).toBeTruthy(); // rules running
  });
});
