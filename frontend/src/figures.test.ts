import { expect, it } from "vitest";
import { formatFigure } from "./figures";

it.each([
  [0.35, "% m/m", "0.4%"],
  [-0.25, "% m/m", "-0.3%"],
  [-0.04, "% m/m", "0.0%"],
  [4.9, "%", "4.9%"],
  [64.5, "change", "65K"],
  [55, "index", "55.0"],
  [null, "%", "-"],
])("%s %s is shown as %s", (value, unit, expected) => {
  expect(formatFigure(value, unit)).toBe(expected);
});
