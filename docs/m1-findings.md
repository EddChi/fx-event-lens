# M1 findings: US CPI, 10 Dec 2026

Notebook: [`notebooks/m1_us_cpi_2026_12.ipynb`](../notebooks/m1_us_cpi_2026_12.ipynb). Run on 13 Dec 2026 against the OANDA practice API. The saved output was cleared on 27 Dec 2026, because the repo is public and OANDA's terms do not allow showing its prices to others. Run the notebook with your own OANDA key to see the candles and the chart.

## Event

- US CPI (November 2026 data), released Thursday 10 Dec 2026 at 08:30 America/New_York.
- Source for the date and time: [BLS CPI release schedule](https://www.bls.gov/schedule/news_release/cpi.htm).
- New York was on EST (UTC-5), so the release time T is 13:30 UTC. London was on GMT, so it was also 13:30 UK time.

## Data checks

- 152 GBP/USD M1 candles from 12:59 to 15:30 UTC. That is every minute in the range, with none missing and none incomplete.
- Bid, ask and mid are all present (`price=MBA`).

## Reaction metrics (spec section 6.2)

| Metric | Value |
|---|---|
| Baseline B (close of 13:29 candle, mid) | 1.30239 |
| pips_t1 | -9.1 |
| pips_t5 | -14.7 |
| pips_t15 | -14.4 |
| pips_t60 | -43.7 |
| max_up_60 | +19.3 |
| max_down_60 | -44.7 |
| range_60 | 64.0 |

GBP/USD spiked up about 19 pips inside the release minute, then fell. It closed that minute 9 pips lower and was about 44 pips lower an hour later.

## Manual check against a public chart

The check used TradingView `OANDA:GBPUSD` on the 1 minute chart, with times in UTC. It was a visual check from a screenshot, not a bar-by-bar comparison.

- The 13:30 bar shows the spike to about 1.3043 and a close near 1.3015, which matches max_up_60 and pips_t1.
- The pre-release level near 1.3024, the dip to about 1.2998 a few minutes after the release, and the low near 1.2979 around 14:05 to 14:15 all match the notebook chart.
- Result: no differences visible at chart resolution. TradingView probably shows bid rather than mid, so differences of a few tenths of a pip would be expected anyway.

## Caveats found

1. **The spread widens just before the release.** The bid/ask spread was 0.3 to 0.5 pips until 13:28. At the close of the 13:29 candle it was 4.6 pips, and by the close of the 13:30 candle it was back to 0.5. Anyone entering in the last seconds before the release pays about 2.3 pips over mid.
2. **The release-minute spike drives max_up_60.** The +19.3 comes from a single wick inside the 13:30 candle. A trader is unlikely to have been filled at that price. Read max_up and max_down as the extremes of the quoted price, not as achievable fills.
3. **The prices are OANDA demo prices.** These can differ slightly from live prices and from other venues. Coinbase GBP/USDC fills will differ more (spec section 4.2, item 7).
4. **Candle timestamps mark the start of the minute.** This was confirmed in the data and is the reason for the timing rule in spec section 6.2.
