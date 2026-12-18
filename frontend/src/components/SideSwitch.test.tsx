import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Metrics } from "../api";
import { PairProvider } from "../pair";
import MetricsTable from "./MetricsTable";
import PipValue from "./PipValue";
import SideSwitch from "./SideSwitch";

const metrics: Metrics = {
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
};

function renderWith(ui: React.ReactNode) {
  render(
    <PairProvider>
      <SideSwitch />
      {ui}
    </PairProvider>,
  );
}

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

describe("USD side", () => {
  it("flips price moves but not trade results, and remembers the choice", () => {
    renderWith(
      <>
        <span data-testid="move">
          <PipValue value={-43.7} />
        </span>
        <span data-testid="result">
          <PipValue value={-43.7} kind="result" />
        </span>
      </>,
    );
    expect(screen.getByTestId("move").textContent).toBe("-43.7");
    fireEvent.click(screen.getByRole("button", { name: "USD side" }));
    expect(screen.getByTestId("move").textContent).toBe("+43.7");
    expect(screen.getByTestId("move").firstElementChild!.className).toBe("up");
    expect(screen.getByTestId("result").textContent).toBe("-43.7");
    expect(window.localStorage.getItem("fxlens.flipped")).toBe("1");
  });

  it("swaps the highest and lowest rows", () => {
    window.localStorage.setItem("fxlens.flipped", "1");
    renderWith(<MetricsTable metrics={metrics} />);
    const highest = screen.getByText("Highest in 60 min").closest("tr")!;
    const lowest = screen.getByText("Lowest in 60 min").closest("tr")!;
    expect(highest.textContent).toContain("+44.7"); // GBP/USD low, seen from the USD side
    expect(lowest.textContent).toContain("-19.3");
    expect(screen.getByText("After 60 min").closest("tr")!.textContent).toContain("+43.7");
    // sizes are still GBP/USD pips, and the page says so
    expect(screen.getByText("Moves in GBP/USD pips, signs flipped for the USD side.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "USD side" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });
});
