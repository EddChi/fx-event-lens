import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { TradeGroup, Trades } from "../api";
import TradesPage from "./Trades";

// Made-up trades.
const group: TradeGroup = {
  heading: "", name: "All", trips: 2, won: 1, profit: 3.5, percent: 0.2, held_hours: 30,
}; // prettier-ignore

const empty: Trades = {
  first: null, last: null, imported_at: null, total: null, fees: 0, holding: null,
  unmatched_usdc: 0, moved_out_usdc: 0, waiting: 0, groups: [], trips: [],
}; // prettier-ignore

const trip = {
  opened: "2026-03-11T12:20:00Z", closed: "2026-03-11T15:20:00Z", held_hours: 3, usdc: 1250,
  paid: 1000, received: 1005, fees: 0.02, profit: 5, percent: 0.5, from_pound: 4,
  from_coinbase: 1, bought_near: ["US CPI"], sold_near: [],
}; // prettier-ignore

const full: Trades = {
  ...empty,
  first: "2026-03-11T12:20:00Z",
  last: "2026-04-11T12:20:00Z",
  imported_at: "2026-12-14T12:00:00Z",
  total: group,
  fees: 0.04,
  holding: { usdc: 100, paid: 80, worth: 78, priced_at: "2026-12-14T11:00:00Z" },
  groups: [{ ...group, heading: "Year sold", name: "2026" }],
  trips: [
    { ...trip, closed: "2026-04-11T12:20:00Z", profit: -1.5, from_pound: null, from_coinbase: null, bought_near: [] },
    trip,
  ], // prettier-ignore
};

function mockApi(data: Trades) {
  const fetchMock = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>(
    async (path) =>
      new Response(
        JSON.stringify(
          path === "/api/trades/import" ? { added: 1, known: 0, unread: { Odd: 2 } } : data,
        ),
        { status: 200 },
      ),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("My trades", () => {
  it("shows the total, what is not sold yet and every sale", async () => {
    mockApi(full);
    render(<TradesPage />);
    expect(
      await screen.findByRole("img", {
        name: "Running total of 2 trades after costs, ending at +£3.50",
      }),
    ).toBeTruthy();
    expect(screen.getByText("1 of 2 (50%)")).toBeTruthy();
    expect(screen.getByText(/That is -£2.00, not counted in the total/)).toBeTruthy();
    expect(screen.getByText("-£1.50", { selector: "span" })).toBeTruthy();
    expect(screen.getByText("Bought near US CPI.")).toBeTruthy();
  });

  it("sends only the USDC rows of a chosen file, then loads the record again", async () => {
    const fetchMock = mockApi(empty);
    render(<TradesPage />);
    expect(await screen.findByText("No round trips yet")).toBeTruthy();
    const head = "ID,Timestamp,Transaction Type,Asset,Quantity Transacted,Notes";
    const file = new File(
      [`User,Sample Person\n${head}\n1,t,Buy,USDC,5,\n2,t,Buy,BTC,1,\n`],
      "a.csv",
    );
    fireEvent.change(screen.getByLabelText("Choose one or more CSV files"), {
      target: { files: [file] },
    });
    expect(
      await screen.findByText(
        "a.csv: 1 rows added, 0 already there. Not understood and left out: 2 Odd.",
      ),
    ).toBeTruthy();
    const sent = fetchMock.mock.calls.find(([p]) => p === "/api/trades/import")!;
    expect(JSON.parse(String(sent[1]?.body))).toEqual({ text: `${head}\n1,t,Buy,USDC,5,` });
    await waitFor(() => expect(fetchMock.mock.calls.length).toBe(3)); // loaded again
  });

  it("does not send a file that is not from Coinbase", async () => {
    const fetchMock = mockApi(empty);
    render(<TradesPage />);
    await screen.findByText("No round trips yet");
    fireEvent.change(screen.getByLabelText("Choose one or more CSV files"), {
      target: { files: [new File(["Date,Amount\n1,2"], "b.csv")] },
    });
    expect(await screen.findByText(/b.csv: not a Coinbase/)).toBeTruthy();
    expect(fetchMock.mock.calls.some(([p]) => p === "/api/trades/import")).toBe(false);
  });

  it("deletes the trades after asking", async () => {
    const fetchMock = mockApi(full);
    render(<TradesPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Delete my trades" }));
    fireEvent.click(screen.getByRole("button", { name: "Yes, delete" }));
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([p, init]) => p === "/api/trades" && init?.method === "DELETE"),
      ).toBe(true),
    );
  });
});
