import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Health, NewsItem, UpcomingEvent } from "../api";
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

function mockApi(responses: Record<string, unknown>) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string) => {
      const key = Object.keys(responses).find((k) => path.startsWith(k));
      if (!key) return new Response("not found", { status: 404 });
      return new Response(JSON.stringify(responses[key]), { status: 200 });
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
    expect(await screen.findByText("Official Bank Rate")).toBeTruthy();
    expect(screen.getByText("Thu 17 Dec")).toBeTruthy();
    expect(screen.getByText("12:00")).toBeTruthy();
    expect(screen.getByText("4.25%")).toBeTruthy();
    expect(screen.getByRole("link", { name: "history" }).getAttribute("href")).toBe(
      "/events/UK_BOE",
    );
    const link = await screen.findByRole("link", { name: "Sterling slips before Bank of England" });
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
    expect(await screen.findByText(/High impact USD and EUR events/)).toBeTruthy();
    expect(screen.getByText(/mentioning USD or EUR/)).toBeTruthy();
    const calls = vi.mocked(fetch).mock.calls.map(([p]) => String(p));
    expect(calls).toContain("/api/events/upcoming?days=7&ccy=USD,EUR&impact=high");
    expect(calls).toContain("/api/news?ccy=USD,EUR&hours=24&limit=50");
  });

  it("asks for the calendar command when there are no events", async () => {
    mockApi({ "/api/events/upcoming": [], "/api/news": [], "/api/health": health });
    renderPage();
    expect(await screen.findByText("fxlens ingest calendar")).toBeTruthy();
  });

  it("says when the API is down", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => {
        throw new TypeError("Failed to fetch");
      }),
    );
    renderPage();
    const errors = await screen.findAllByText(
      "Could not reach the API. Is `fxlens serve` running?",
    );
    expect(errors.length).toBe(2);
  });
});
