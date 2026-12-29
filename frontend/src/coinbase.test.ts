import { describe, expect, it } from "vitest";
import { formatHeld, formatPercent, formatResult, trimExport } from "./coinbase";

const head = "ID,Timestamp,Transaction Type,Asset,Quantity Transacted,Notes";

describe("trimExport", () => {
  it("keeps only the headings and the USDC rows of a transaction history", () => {
    const text = `\r\nTransactions\r\nUser,Sample Person,1\r\n${head}\r\n1,t,Buy,USDC,5,x\r\n2,t,Send,BTC,1,to y\r\n3,t,Buy,BTC,1,for 5 USDC\r\n`;
    expect(trimExport(text)).toBe(`${head}\n1,t,Buy,USDC,5,x\n3,t,Buy,BTC,1,for 5 USDC`);
  });

  it("keeps every row of a Pro report", () => {
    const text =
      "type,time,amount,balance,amount/balance unit\nmatch,t,-5,1,GBP\nmatch,t,6,6,USDC\n";
    expect(trimExport(text)).toBe(text.trim());
  });

  it("refuses another file", () => {
    expect(trimExport("Date,Amount\n1,2")).toBeNull();
  });
});

it("writes results with their sign", () => {
  expect([12.341, -5, 0.001, -0.001].map(formatResult)).toEqual([
    "+£12.34",
    "-£5.00",
    "£0.00",
    "£0.00",
  ]);
  expect([0.5, -0.001, -1.2].map(formatPercent)).toEqual(["+0.50%", "0.00%", "-1.20%"]);
});

it("writes how long in the unit that fits", () => {
  expect([0.5, 1, 26, 72].map(formatHeld)).toEqual(["30 min", "1 hour", "26 hours", "3 days"]);
});
