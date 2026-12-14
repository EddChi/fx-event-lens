# 0003: How a price reaction is measured

Status: accepted, 13 Dec 2026 (gap rules made exact on 14 Dec 2026)

## Context

A "move after the release" can be measured in several ways, and small choices change the
numbers. OANDA stamps each candle with its start time, which the first draft of the spec
got wrong by one minute.

## Decision

- Prices are GBP/USD mid closes from OANDA M1 candles. A candle stamped `s` covers
  `[s, s + 1 min)`.
- Baseline B is the close of the candle stamped one minute before the release, so nothing
  from the release minute leaks into it.
- `pips_tN` is the move from B to the last close known at T + N minutes, for N = 1, 5, 15
  and 60.
- `max_up_60`, `max_down_60` and `range_60` use the highs and lows of the hour after
  the release.
- A price older than 5 minutes, or 5 or more missing minutes in a row in the hour, gives
  NULL with a reason. Values are never filled in.

## Consequences

- The numbers match the M1 notebook exactly, and the notebook was checked against
  TradingView (`docs/m1-findings.md`, `docs/verification.md`).
- Highs and lows are quoted extremes, often one wick in the release minute. They show what
  the market touched, not what a trader could have been filled at. The pages say so.
- Moves are measured against the previous price, not against a consensus forecast, because
  historical forecasts are not freely available (see 0004).
