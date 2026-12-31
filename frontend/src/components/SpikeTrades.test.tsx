import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Spikes, SpikeTrade } from "../api";
import SpikeTrades, { held, pounds } from "./SpikeTrades";

const trade: SpikeTrade = {
  bought_at: "2027-01-08T13:30:00Z",
  buy_price: 0.7761,
  target: 0.78,
  sold_at: "2027-01-08T13:35:00Z",
  sell_price: 0.78,
  reached: true,
  profit: 5.01,
};

const spikes: Spikes = {
  since: "2026-12-30T00:00:00Z",
  stake: 1000,
  checked_to: "2027-01-10T09:00:00Z",
  order: { set_at: "2027-01-10T08:00:00Z", normal: 0.7812, price: 0.7772 },
  trades: [],
};

function show(body: Spikes) {
  vi.stubGlobal("fetch", async () => new Response(JSON.stringify(body), { status: 200 }));
  render(<SpikeTrades />);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Coinbase price spikes", () => {
  it("adds up the trades and lists them", async () => {
    const lost = {
      ...trade,
      bought_at: "2027-01-05T10:00:00Z",
      sold_at: "2027-01-06T10:00:00Z",
      sell_price: 0.77,
      reached: false,
      profit: -7.88,
    };
    show({ ...spikes, trades: [trade, lost] });
    const total = await screen.findByText(/Total since Wed 30 Dec 2026/);
    expect(total.nextSibling?.textContent).toBe("-£2.87");
    expect(screen.getByText("Made money").nextSibling?.textContent).toBe("1 of 2 trades");
    expect(screen.getByText("5 min")).toBeTruthy();
    expect(screen.getByText("24 h, not back at normal")).toBeTruthy();
    expect(screen.getByText("0.7772")).toBeTruthy();
  });

  it("does not count an open trade in the total", async () => {
    const open = { ...trade, sold_at: null, sell_price: null, reached: null, profit: null };
    show({ ...spikes, order: null, trades: [open] });
    expect(await screen.findByText("Still open")).toBeTruthy();
    expect(screen.getByText("No trades yet")).toBeTruthy();
    expect(screen.queryByText("Order waiting at")).toBeNull();
  });

  it("says when nothing has been checked yet", async () => {
    show({ ...spikes, checked_to: null, order: null });
    expect(await screen.findByText(/Not started yet/)).toBeTruthy();
  });

  it("writes money and time plainly", () => {
    expect([pounds(5), pounds(-7.9)]).toEqual(["+£5.00", "-£7.90"]);
    expect(held("2027-01-01T00:00:00Z", "2027-01-01T03:20:00Z")).toBe("3 h 20 min");
  });
});
