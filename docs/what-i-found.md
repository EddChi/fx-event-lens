# What I found

How GBP/USD moved around seven kinds of high-impact release, from January 2025 to December 2026. These numbers come from the database as it stood on 14 Dec 2026. You can reproduce them with `fxlens compute reactions --event <code>`, or look them up on each event's history page.

## How the numbers are measured

All moves are in pips, on OANDA mid prices, and are measured against B, the close of the minute before the release. The definitions are in [SPEC.md](SPEC.md) section 6.2 and [ADR 0003](adr/0003-reaction-metric-definition.md).

- "1 min" and "60 min" are the move from B to the close of the last full minute before that point.
- "Range" is the high minus the low over the first 60 minutes.
- Medians are of the size of the move (ignoring direction), so one huge release does not drag the figure around.

## Summary

| Event | Releases | Median move after 1 min | Median move after 60 min | Median range in 60 min | Largest range | 1 min direction still right at 60 min |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| US Non-Farm Payrolls | 23 | 19.7 | 31.6 | 59.4 | 159.4 | 18 of 23 |
| FOMC decision | 16 | 12.8 | 29.6 | 64.0 | 101.8 | 11 of 16 |
| BoE decision | 15 | 14.5 | 21.9 | 45.4 | 91.6 | 10 of 15 |
| US GDP (advance) | 8 | 3.2 | 17.1 | 32.5 | 60.2 | 4 of 8 |
| US CPI | 23 | 22.8 | 13.6 | 48.4 | 87.0 | 19 of 23 |
| US PCE | 22 | 3.2 | 10.0 | 28.2 | 41.2 | 13 of 22 |
| US Retail Sales | 23 | 4.6 | 5.4 | 25.0 | 67.4 | 10 of 23 |

## What stands out

1. **CPI moves fastest, then fades.** CPI has the largest first-minute move of any event (median 22.8 pips). By 60 minutes the median move is down to 13.6. Even so, the direction of the first minute was still the direction at 60 minutes in 19 of 23 releases. The first move sets the direction, but most of it is given back.

2. **FOMC builds over the hour.** The first minute is modest (12.8), and the move at 60 minutes is more than twice that (29.6). The 60 minute move was bigger than the 1 minute move in 14 of 16 meetings. The press conference starts 30 minutes after the statement, and several meetings turned round during it:
   - 30 Jul 2025: +3.7 at 15 minutes, -52.4 at 60.
   - 17 Sep 2025: +30.0 at 15 minutes, -28.2 at 60.
   - 18 Mar 2026: -4.1 at 15 minutes, -51.1 at 60.

   The first minute after an FOMC statement says little about where the hour ends.

3. **NFP has the biggest tails.** Payrolls has the largest single moves in the data:
   - 1 Aug 2025: +150.9 pips at 60 minutes, with a range of 159.4. Payrolls came in at 73,000 against about 110,000 expected, and earlier months were revised sharply lower.
   - 10 Jan 2025: -99.3 in the first minute.

   The first minute's direction held at 60 minutes in 18 of 23 releases.

4. **BoE decisions move sterling more than most US data.** The median 60 minute move is 21.9 pips, behind only NFP and FOMC. The biggest was 8 May 2025 (+81.6). That day the Bank cut rates, but two members voted to hold, which the market read as hawkish.

5. **PCE and Retail Sales barely move in the first minute.** Their median first-minute moves (3.2 and 4.6 pips) are about the size of the spread before a release, which was 4.6 pips in the M1 check ([m1-findings.md](m1-findings.md)). For Retail Sales, the first minute's direction matched the 60 minute direction in only 10 of 23 releases, which is no better than a coin toss.

6. **GDP looks bigger than it is.** Five of the eight advance GDP releases came out at the same minute as PCE (30 Apr 2025, 20 Feb 2026, 30 Apr 2026, 30 Jul 2026, 29 Oct 2026). Its 60 minute figure mixes both releases and other news, and eight releases is too few to read much into.

## Limits

- **Small samples.** There are about two years of releases: 23 for the monthly data, fewer for central banks. One unusual release can move a median.
- **Joint releases.** These times are shared, so their moves are counted under each event:
  - GDP and PCE, five times (see point 6).
  - NFP and Retail Sales, on 16 Dec 2025 and 6 Mar 2026.
  - On 18 Dec 2025 the BoE decision (12:00) and the delayed US CPI (13:30) fell on the same day, but in separate windows.
- **Size, not cause.** The tool stores the actual values but not the forecast for past releases, because the Forex Factory feed only covers the current week. So it can say how far the price moved, but not whether that matched the size of the surprise.
- **Mid prices.** Spreads widen around releases, so a trade would have done worse than these moves. The highs and lows are often single wicks in the release minute (see [m1-findings.md](m1-findings.md)).
- **The 60 minute figure includes other news.** That includes the FOMC press conference and anything else released in the hour.
- **Gaps from the US government shutdown.** The October 2025 CPI was never published, and the October payroll figures only came out alongside November's on 16 Dec 2025. Several releases came out late (for example CPI on 18 Dec 2025 and NFP on 20 Nov 2025), and they are measured at the time they actually came out.

## Spot checks

Two large moves checked against news reports from the day:

- **1 Aug 2025 NFP, +150.9 at 60 minutes.** Reports say the dollar fell sharply after a weak July jobs report with large downward revisions ([Kitco/Reuters](https://www.kitco.com/news/off-the-wire/2025-08-01/dollar-tumbles-traders-bet-more-us-rate-cuts-after-weak-jobs-report), [FXStreet](https://www.fxstreet.com/news/nonfarm-payrolls-set-to-show-hiring-moderated-in-july-as-us-labor-market-cools-202508010500)). That matches a strong rise in GBP/USD.
- **8 May 2025 BoE, +81.6 at 60 minutes.** Reports say sterling rose even though the Bank cut rates, because the vote was split with two members for a hold ([Kitco/Reuters](https://www.kitco.com/news/off-the-wire/2025-05-08/sterling-rises-even-boe-cuts-rates-britain-poised-us-trade-deal), [Bank of England](https://www.bankofengland.co.uk/monetary-policy-summary-and-minutes/2025/may-2025)).

The 10 Dec 2026 CPI figures match the M1 notebook exactly; see [verification.md](verification.md).
