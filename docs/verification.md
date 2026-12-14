# Verification log

Manual checks of computed results against independent sources (spec section 10).

## 14 Dec 2026: reaction metrics (M3)

Run on GBP/USD M1 candles from the OANDA practice API:

```
fxlens ingest prices --event US_CPI
fxlens compute reactions --event US_CPI
fxlens compute reactions --event US_FOMC
```

Result: 23 US CPI releases (Jan 2025 to Dec 2026) and 16 FOMC decisions (Jan 2025 to
Dec 2026) computed. Every window had 152 candles and no metric was NULL.

### US CPI, 10 Dec 2026 13:30 UTC, compared with M1

The command reproduces the M1 notebook figures exactly. The M1 release-minute high was
checked by hand on TradingView (see `docs/m1-findings.md`).

| Metric | M1 notebook | `compute reactions` |
|---|---|---|
| B | 1.30239 | 1.30239 |
| t1 | -9.1 | -9.1 |
| t5 | -14.7 | -14.7 |
| t15 | -14.4 | -14.4 |
| t60 | -43.7 | -43.7 |
| max up | +19.3 | +19.3 |
| max down | -44.7 | -44.7 |
| range | 64.0 | 64.0 |

### Release times across clock changes

The table prints UK time. These rows show the US/UK DST handling is right:

| Release | UK time | Why |
|---|---|---|
| CPI 12 Mar 2025, 11 Mar 2026 | 12:30 | US already on summer time, UK not yet |
| CPI in UK summer (for example 15 Jul 2025) | 13:30 | both on summer time |
| FOMC 19 Mar 2025, 18 Mar 2026 | 18:00 | US already on summer time, UK not yet |
| FOMC 29 Oct 2025, 28 Oct 2026 | 18:00 | UK back on GMT, US still on summer time |
| FOMC in winter (for example 10 Dec 2025) | 19:00 | both on standard time |

### Release dates affected by the 2025 US government shutdown

Taken from FRED: September 2025 CPI came out on Fri 24 Oct 2025, October 2025 CPI was
never published, and November 2025 CPI came out on Thu 18 Dec 2025. No release is
missing or duplicated around those dates.

### First-print actuals compared with BLS

`fxlens ingest history` computes the CPI change from the index to 2 dp. Rounded to 1 dp
it matches the BLS news releases checked on 14 Dec 2026:

| Release | Our actual / previous | BLS (seasonally adjusted, m/m) |
|---|---|---|
| 14 Jul 2026 (June data) | -0.42 / 0.47 | -0.4 / +0.5 ([release](https://www.bls.gov/news.release/archives/cpi_07142026.htm)) |
| 10 Dec 2026 (November data) | -0.08 / 0.35 | -0.1 / +0.4 ([release](https://www.bls.gov/news.release/archives/cpi_12102026.htm)) |
