# 0004: Free data sources, raw responses archived

Status: accepted, 14 Dec 2026

## Context

The project should run on free accounts. Every free source has limits, and some are
unofficial.

## Decision

| Need | Source | Limit that matters |
|---|---|---|
| Prices | OANDA v20 practice API | 5000 candles per request; the `to` time is exclusive |
| US release dates and first-print values | FRED and ALFRED | dates only, no time of day |
| Release times of day | seed CSVs checked against the official calendars | kept by hand |
| This week's calendar and forecasts | Forex Factory weekly JSON feed | unofficial, no actuals, blocks clients that ask too often |
| Headlines | Finnhub `/news` | on the free plan, `forex` returned 1 item, so `general` is also fetched |

Every vendor response is saved as JSON under `data/raw/` (git-ignored) before it is
parsed, and every command can be re-run without changing the result.

## Consequences

- No consensus history: the analysis uses actual against previous. Forex Factory
  snapshots are kept from now on, so a forecast history builds up for a later version.
- If a parser turns out to be wrong, the raw files can be parsed again without asking the
  vendors.
- Vendor data is never committed, which keeps the repo within each licence.
