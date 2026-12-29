import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PriceAlert } from "../api";
import PriceAlerts from "./PriceAlerts";

const level: PriceAlert = {
  id: 1,
  market: "USDC-GBP",
  direction: "up",
  price: 0.785,
  percent: null,
  minutes: null,
  created_at: "2026-12-30T09:00:00Z",
  done: false,
  last_hit_at: null,
  last_price: null,
  last_sent_at: null,
};
const move: PriceAlert = {
  ...level,
  id: 2,
  market: "GBP_USD",
  direction: "either",
  price: null,
  percent: 0.5,
  minutes: 60,
  last_hit_at: "2026-12-30T10:03:00Z",
  last_price: 1.348,
  last_sent_at: "2026-12-30T10:05:00Z",
};

function mockApi(alerts: PriceAlert[], save?: () => Response) {
  const fetchMock = vi.fn<(path: string, init?: RequestInit) => Promise<Response>>(
    async (_path, init) => {
      if (init?.method === "POST")
        return save?.() ?? new Response(JSON.stringify(level), { status: 201 });
      if (init?.method === "DELETE") return new Response(null, { status: 204 });
      return new Response(JSON.stringify(alerts), { status: 200 });
    },
  );
  vi.stubGlobal("fetch", fetchMock);
  render(
    <MemoryRouter>
      <PriceAlerts />
    </MemoryRouter>,
  );
  return fetchMock;
}

function sentBody(fetchMock: ReturnType<typeof mockApi>) {
  const post = fetchMock.mock.calls.find(([, init]) => init?.method === "POST");
  return post && JSON.parse(String(post[1]?.body));
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Price alerts", () => {
  it("lists what is waiting and what was reached", async () => {
    mockApi([move, level, { ...level, id: 3, done: true, last_hit_at: "2026-12-30T11:00:00Z", last_price: 0.785 }]); // prettier-ignore
    expect(await screen.findByText("GBP/USD moves 0.5% within 1 hour")).toBeTruthy();
    expect(screen.getByText("Last went off Wed 30 Dec 2026, 10:03, at 1.3480")).toBeTruthy();
    expect(screen.getAllByText("USDC-GBP rises to 0.7850")).toHaveLength(2);
    expect(screen.getByText("Reached Wed 30 Dec 2026, 11:00")).toBeTruthy();
  });

  it("saves a price", async () => {
    const fetchMock = mockApi([]);
    await screen.findByText(/No alerts waiting/);
    fireEvent.click(screen.getByRole("button", { name: "Falls to" }));
    fireEvent.change(screen.getByLabelText("Price"), { target: { value: "0.7725" } });
    fireEvent.click(screen.getByRole("button", { name: "Save alert" }));
    await waitFor(() =>
      expect(sentBody(fetchMock)).toEqual({ market: "USDC-GBP", direction: "down", price: 0.7725 }),
    );
    await waitFor(() => expect(fetchMock.mock.calls.length).toBe(3)); // list reloaded
  });

  it("saves a fast move", async () => {
    const fetchMock = mockApi([]);
    fireEvent.click(screen.getByRole("button", { name: "GBP/USD" }));
    fireEvent.click(screen.getByRole("button", { name: "Moves fast" }));
    fireEvent.click(screen.getByRole("button", { name: "15 min" }));
    fireEvent.click(screen.getByRole("button", { name: "Save alert" }));
    await waitFor(() =>
      expect(sentBody(fetchMock)).toEqual({
        market: "GBP_USD",
        direction: "either",
        percent: 0.5,
        minutes: 15,
      }),
    );
  });

  it("says why an alert was not saved", async () => {
    mockApi([], () => new Response(JSON.stringify({ detail: "20 alerts are already waiting." }), { status: 422 })); // prettier-ignore
    fireEvent.change(screen.getByLabelText("Price"), { target: { value: "0.8" } });
    fireEvent.click(screen.getByRole("button", { name: "Save alert" }));
    expect((await screen.findByRole("alert")).textContent).toContain("already waiting");
  });

  it("deletes an alert", async () => {
    const fetchMock = mockApi([level]);
    fireEvent.click(
      await screen.findByRole("button", { name: "Delete: USDC-GBP rises to 0.7850" }),
    );
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(
          ([p, init]) => p === "/api/price-alerts/1" && init?.method === "DELETE",
        ),
      ).toBe(true),
    );
  });
});
