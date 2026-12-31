# FX Event Lens: Project Specification

> Working name. Status: **Draft v0.2** (13 Dec 2026). Owner: Eddy Chi.
> Decisions are recorded in section 12. Update this file whenever a decision or plan changes.

---

## 1. Purpose

A tool that helps a discretionary GBP/USD trader to:

1. **See what's coming up**: scheduled economic events (CPI, NFP, FOMC, BoE decisions and so on) and relevant headlines that could move the market.
2. **See what happened last time**: for any past release, an interactive price chart of the minutes before and after it, with the release time marked and the reaction measured.

The question it answers: *"FOMC is on Wednesday. What did GBP/USD do in the first 5, 15 and 60 minutes after the last 8 FOMC decisions?"*

### Non-goals (v1)
- **No order placement or automated trading.** The tool only reads and analyses data. Execution can be considered after v1, and only on a demo account.
- No predictions or trade signals. It shows descriptive statistics, not advice.
- No multi-user accounts or auth. It's a single-user local app. Since 22 Dec 2026 there can also be a hosted copy for the same single user, behind a sign-in (section 27).
- No real-time tick streaming. Polling at minute level is enough.

---

## 2. Scope

### v1 in scope
| Area | Included |
|---|---|
| Instruments | **GBP/USD** only in v1. The schema stays pair-agnostic so EUR/USD and USD/JPY can be added later. EUR/USD was added in v2 (section 15). |
| Currencies' events | **USD** and **GBP** high-impact events (catalogue in section 5) |
| Upcoming calendar | The current week's events, with forecast and previous values where available |
| News | Latest forex headlines, filterable by currency |
| Historical reactions | Per-event window chart plus reaction metrics; comparison across past releases of the same event |

### Later (v2+ backlog)
- More pairs, plus a "surprise vs consensus" analysis once enough forecast history exists (section 4.3). EUR/USD started 16 Dec 2026, see section 15.
- Headline sentiment scoring (reuse the IMDb/DistilBERT work). Started 16 Dec 2026 with FinBERT, see section 14.
- Alerts (for example Telegram/email 15 min before a high-impact event). Started 15 Dec 2026, see section 13.
- Overlay of the user's own trades from an exported Coinbase CSV. Started 29 Dec 2026 as its own page, see section 40.

---

## 3. User stories and acceptance criteria

| ID | Story | Acceptance criteria |
|---|---|---|
| US-1 | As a trader, I want to see this week's high-impact USD/GBP events in **UK time** | List shows title, currency, impact, UK-local time, forecast, previous. Times are correct across BST/GMT changes. |
| US-2 | I want the latest forex headlines | At least the last 24h of headlines, each with source, timestamp (UK) and link. Duplicates removed. |
| US-3 | I want to click a past event and see the price chart around it | Chart shows T−30 min to T+120 min of GBP/USD M1 candles, a vertical marker at release time T, zoom and pan, and a crosshair tooltip. |
| US-4 | I want the reaction quantified | For each event: pip change at T+1, +5, +15 and +60 min; max up/down excursion within 60 min; range. Values must match the candle data shown. |
| US-5 | I want to compare the last N releases of the same event | Table plus small-multiple charts for the last N (default 8) releases, with mean and median absolute move at each horizon. |
| US-6 | I want to know the data is trustworthy | Every event and price row stores its source and fetch time. The UI flags events whose exact release time is unverified. |

---

## 4. Data sources (checked 12 Dec 2026, re-verify before building)

### 4.1 Source matrix

| Need | Primary | Fallback | Cost | Key limits and caveats |
|---|---|---|---|---|
| **Historical intraday prices** | **OANDA v20 REST API** (demo account) | Dukascopy tick data | Free | OANDA: free unlimited-time demo account, FCA-regulated in the UK. Candles back to 2005, M1 and S5 granularities. Demo prices can differ slightly from live. Dukascopy: the official route is now an S3 *Requester Pays* bucket (needs AWS credentials, small cost). Community libraries use the older public feed, which is unofficial. |
| **Upcoming calendar (forecast/previous)** | Forex Factory weekly JSON feed (`nfs.faireconomy.media/ff_calendar_thisweek.json`) | Finance Calendar API (paid, from ~US$10/yr) or FMP Premium | Free | **Unofficial**, no SLA, current week only. **No actuals** in the free feed. Rate-limited: exceeding it returns an HTML "Request Denied" page for ~5 min, so fetch at most a few times a day and cache. `fxlens ingest calendar` refuses to fetch again within 5 minutes of the last fetch unless `--force` is given. |
| **Historical release dates and actuals (US)** | **FRED / ALFRED API** (St. Louis Fed) | None | Free (API key) | Gives release **dates**, not times of day, so a release-time table is needed (section 4.2). ALFRED vintages give the *first-print* value, not the revised one. |
| **Historical release dates and actuals (UK)** | ONS API (`api.beta.ons.gov.uk/v1`): release calendar search plus time series data | Manual seed CSV | Free, no key | Used since 18 Dec 2026 (section 21). Gives exact release times. Values are the latest published, so GDP and retail sales backfills include revisions. Bulletin titles vary, so matching is loose. |
| **Central bank decisions** | Official calendars (federalreserve.gov FOMC calendar, BoE MPC dates) | None | Free | About 8 meetings a year each. Seeded manually into a CSV committed to the repo. |
| **News headlines** | **Finnhub** `/news?category=forex` | Official RSS (BoE, Fed press releases) | Free (API key) | Free tier allows 60 calls/min, personal non-commercial use only. Alpha Vantage NEWS_SENTIMENT was rejected because its free tier is 25 requests/day. The key is sent in the `X-Finnhub-Token` header, not the URL. Checked on a live run on 14 Dec 2026: `category=forex` works on the free plan but returned only 1 item, while `category=general` returned 100. `fxlens ingest news` therefore fetches both by default and stores the category on each row; filtering by currency happens when reading (`/api/news?ccy=`). HTML in summaries is stripped before storing; the raw response keeps the original. |
| **Chart library** | TradingView **Lightweight Charts** | Plotly | Free | Apache-2.0. **Must display TradingView attribution** (`attributionLogo` option). Supports series markers for event lines. |

### 4.2 Known data problems (handle these deliberately)

1. **Release *time* is not in FRED/ALFRED.** You must keep `event_definitions.release_time_local` + `release_tz`, for example:
   - US CPI / NFP / Retail Sales: 08:30 `America/New_York`
   - FOMC statement: 14:00 `America/New_York` (press conference 14:30)
   - BoE Bank Rate decision: 12:00 `Europe/London`
   - UK CPI / GDP / labour market: 07:00 `Europe/London`

   These are typical times, not guaranteed. Verify each against the official calendar and set `time_verified = false` until checked. Each definition stores `time_source`, the page that confirms its time. All ten were checked on 14 Dec 2026 (see `seeds/README.md`). A release that happened at an unusual time gets an explicit time in the seed date file, for example the BoE decision at 12:02 on 8 May 2025.
2. **DST mismatch.** The US and UK change clocks on different dates (about 2 to 3 weeks apart in March and about 1 week in Oct/Nov). Store everything in **UTC**, convert using IANA zones (`zoneinfo`), and never hard-code offsets. Write tests for the mismatch weeks.
3. **Historical consensus forecasts are not freely available.** Free official sources give actuals; consensus is a commercial dataset. Mitigation for v1:
   - Measure "actual vs previous" plus the *price reaction*, not "actual vs consensus".
   - **Snapshot the Forex Factory weekly feed** (stored raw, append-only) so that a forecast history builds up from now on. After a few months this enables the v2 surprise analysis.
4. **Bid/ask/mid.** Choose one price series and state it. Default: **mid** candles for charts and **bid/ask** stored for spread analysis. Spreads widen sharply at release time, and that is a real cost to the trader.
5. **Candle requests.** OANDA returns at most 5000 candles per request, so long ranges are split into chunks of 4000. The `to` time is exclusive: in M1, a request for 12:59 to 15:31 returned the candles stamped 12:59 to 15:30.
6. **Candle gaps.** No M1 candle is returned for minutes with no price change, and markets close at weekends. Charts must not interpolate silently, and metrics must use the last available close at or before each horizon.
7. **Your trading venue is not interbank cable.** Converting GBP to USDC on Coinbase is not the same price as OANDA GBP/USD (stablecoin spread plus venue fees). Treat OANDA as the *reference market* and keep in mind that fills on Coinbase will differ.
8. **Licensing.** Finnhub free is personal-use only. The Forex Factory feed is unofficial. Keep the repo free of redistributed raw data: commit seed CSVs you wrote yourself, never bulk vendor data.

### 4.3 Accounts and keys needed before M1
- [ ] OANDA **demo** account plus personal access token (practice endpoint `api-fxpractice.oanda.com`)
- [ ] FRED API key
- [ ] Finnhub API key

All stored in `.env` (git-ignored), with a committed `.env.example`.

---

## 5. Event catalogue (v1)

| Code | Event | Ccy | Source of dates/actuals | Typical time (local) |
|---|---|---|---|---|
| `US_NFP` | Non-Farm Payrolls | USD | FRED (Employment Situation) | 08:30 ET |
| `US_CPI` | CPI (headline and core) | USD | FRED (CPI release) | 08:30 ET |
| `US_FOMC` | FOMC rate decision | USD | Seed CSV (Fed calendar) | 14:00 ET |
| `US_FOMC_MIN` | FOMC meeting minutes (added 28 Dec 2026) | USD | Seed CSV (Fed calendar), three weeks after each decision | 14:00 ET |
| `US_PCE` | Core PCE | USD | FRED (Personal Income and Outlays) | 08:30 ET |
| `US_GDP` | GDP (advance) | USD | FRED | 08:30 ET |
| `US_RETAIL` | Retail Sales | USD | FRED | 08:30 ET |
| `US_PPI` | PPI, final demand (added 28 Dec 2026) | USD | FRED (PPI release) | 08:30 ET |
| `US_JOLTS` | JOLTS job openings (added 28 Dec 2026, medium impact) | USD | FRED (JOLTS release) | 10:00 ET |
| `US_ADP` | ADP private payrolls (added 28 Dec 2026, medium impact) | USD | FRED (ADP release) | 08:15 ET |
| `US_CLAIMS` | Weekly jobless claims (added 28 Dec 2026, medium impact) | USD | FRED release 180 (ICSA) | 08:30 ET, Thursdays |
| `US_ISM_MFG` | ISM Manufacturing PMI (added 28 Dec 2026) | USD | Seed CSV (ISM press releases and calendar) | 10:00 ET |
| `US_ISM_SVC` | ISM Services PMI (added 28 Dec 2026) | USD | Seed CSV (ISM press releases and calendar) | 10:00 ET |
| `US_UMICH` | Michigan consumer sentiment, preliminary (added 28 Dec 2026, medium impact) | USD | Seed CSV (the university's list) | 10:00 ET |
| `US_CB_CONF` | Conference Board consumer confidence (added 28 Dec 2026, medium impact) | USD | Seed CSV (its press releases) | 10:00 ET |
| `UK_BOE` | BoE Bank Rate decision | GBP | Seed CSV (BoE MPC dates) | 12:00 UK |
| `UK_CPI` | UK CPI | GBP | ONS (section 21) | 07:00 UK |
| `UK_GDP` | UK GDP (monthly) | GBP | ONS (section 21) | 07:00 UK |
| `UK_LABOUR` | UK labour market (unemployment/wages) | GBP | ONS (section 21) | 07:00 UK |
| `UK_RETAIL` | UK retail sales (added 18 Dec 2026, medium impact on Forex Factory) | GBP | ONS (section 21) | 07:00 UK |

**FOMC minutes** (added 28 Dec 2026, Eddy's ask, after they were the week's only event and had no chart): past releases from 8 Jan 2025, and since the same day back to 2017 (section 34), each date and time checked on the Fed's own press release. They have no figure, so no actual, forecast or previous. They count as one more event wherever a rule or a page covers "every event".

**ISM reports** (added 28 Dec 2026, Eddy's ask that every event has its own chart): FRED does not carry them, so their dates are kept by hand, 24 past releases of each since January 2025 and ISM's own calendar for 2027. Their figures are never committed: this repo is public, and ISM's terms allow personal viewing but not copying or archiving. Section 33 says how they reach the private database. The forecast is saved from the calendar as for the other events.

**PPI, JOLTS and ADP** (added 28 Dec 2026, same ask): FRED has all three, so their dates and results come in by themselves. JOLTS is a level and not a change. It is stored in thousands, and shown and compared to the nearest ten thousand as calendars write it (7.74M). FRED gives ADP in single persons, stored here in thousands. The impact is this project's own rating. JOLTS shares some release times with ISM, for example 5 Jan 2027, and both then show the same move. ADP also publishes a weekly estimate, which is not tracked.

**Consumer sentiment and confidence** (added 28 Dec 2026, same ask): Finance Calendar holds ten years of forecasts and results for both, so they came before weekly jobless claims, which it has no past forecasts for. Of Michigan's two readings a month only the preliminary one is an event here, because the final one is mostly known by then. Its previous figure is the final reading of the month before. The Conference Board's dates come from its press releases: some were posted days late on PR Newswire, so the day printed on the release is used. As with ISM, neither publisher clearly allows its figures to be stored or shown, so they stay in the private databases (section 33). FRED has Michigan's index, but a month late.

**Weekly jobless claims** (added 28 Dec 2026, same ask): new claims for unemployment benefit in the week before, from FRED since 2017, stored in thousands. They come out on Thursdays, or on the day before when the Thursday is a public holiday. Four things differ from the monthly events:

- **Shared weeks are left out.** CPI, PPI, GDP and retail sales often come out in the same minute, and their move would be credited to the claims. `fxlens ingest history` stores a week only when no other event is stored at that time, so claims are read after the other events, and a week stored too early is removed.
- **No past forecasts:** Finance Calendar has none, so past weeks show their figure and no surprise. New weeks get Forex Factory's forecast.
- **More claims are bad news for the dollar**, so a figure over its forecast says "Above" and not "Beat". The UK unemployment rate now does the same.
- **2027 dates** follow the rule above, and are the same days of the year as in 2021, when the holidays fell on the same weekdays.

**Seeded dates that change:** `fxlens seed` removes a future date that is no longer in its file and never touches a past one. Added on 28 Dec 2026 because the October 2027 FOMC meeting no longer has a policy decision (Fed announcement of 12 Nov 2026), so its row was taken out of `fomc_dates.csv`.

FRED `release_id`s are pinned in `seeds/event_definitions.csv`, each checked on its FRED page (14 Dec 2026, the last three on 28 Dec). Never hard-code a guessed ID.

| Code | FRED release | Series | Headline (`value_transform`) |
|---|---|---|---|
| `US_NFP` | 50 Employment Situation | `PAYEMS` | change in thousands of jobs (`diff`) |
| `US_CPI` | 10 Consumer Price Index | `CPIAUCSL` | % m/m (`pct_change`) |
| `US_PCE` | 54 Personal Income and Outlays | `PCEPILFE` | % m/m (`pct_change`) |
| `US_GDP` | 53 Gross Domestic Product | `GDPC1` | % q/q annualised (`annualised_pct_change`) |
| `US_RETAIL` | 9 Advance Monthly Sales for Retail and Food Services | `RSAFS` | % m/m (`pct_change`) |
| `US_PPI` | 46 Producer Price Index | `PPIFIS` | % m/m (`pct_change`) |
| `US_JOLTS` | 192 Job Openings and Labor Turnover Survey | `JTSJOL` | thousands of openings (`openings`) |
| `US_ADP` | 194 ADP National Employment Report | `ADPMNUSNERSA` | change in thousands of jobs (`diff_thousands`) |

How `fxlens ingest history` fills `actual` and `previous` (decided 14 Dec 2026):
- Both use the data **as published on the release day** (ALFRED vintage), so later revisions do not leak in.
- A FRED release date is kept only if it added a new observation period. This keeps the GDP advance estimate and drops the second and third estimates.
- A change is only computed between consecutive periods. If a period was never published (for example October 2025 CPI, cancelled during the US government shutdown), `actual` stays NULL.
- Values are computed from index levels and kept to 4 dp, then rounded once to the 1 dp the agency publishes. Until 28 Dec 2026 they were rounded to 2 dp first, so December 2024 retail sales (0.4499%) showed as 0.5 instead of the official 0.4. The comparison with Finance Calendar found five figures that were 0.1 too high.
- FRED gives only the day of a release. The time is the event's usual one, except for the releases in `seeds/release_time_exceptions.csv`. The same comparison found three core PCE releases that BEA published at 10:00 and we had stored at 08:30, so their reactions were measured 90 minutes too early. `fxlens seed` moves such a release and drops its reactions, and the next update measures them again.
- `forecast` is not set from FRED (section 4.2, item 3). Since 18 Dec 2026 it is filled from the stored Forex Factory snapshots by `fxlens compute forecasts` (section 20).

---

## 6. Architecture

```
            ┌───────────────── explicit CLI commands (Typer) ─────────────────┐
            │  fxlens ingest calendar | ingest history | ingest prices | ...   │
            └──────────────┬──────────────────────────────────────────────────┘
                           │  (idempotent upserts, raw payload archived)
   OANDA ─┐                ▼
   FRED  ─┼──► source clients ──► normalisers ──► SQLite/Postgres ◄── FastAPI (read-only REST)
   FF    ─┤    (one per vendor)   (UTC, units)                        │
   Finnhub┘                                                           ▼
                                                        React + Lightweight Charts UI
```

### Design principles
- **Explicit, not magic:** every data pull is a named CLI command you run yourself (or a cron/GitHub Actions job that calls the same command). The API never fetches from vendors on page load. Its only writes are saving, stopping and deleting paper trading rules (section 23, decided 18 Dec 2026), and saving and deleting price alerts (section 38).
- **Idempotent:** re-running a command for the same date range changes nothing. Upserts use natural keys.
- **Provenance:** every row has `source` (and `fetched_at` where the vendor data can change). Raw vendor responses are archived as JSON files under `data/raw/<vendor>/...` (git-ignored), one file per request, decided 14 Dec 2026. Re-fetching the same range overwrites the same file. Calendar and news fetches are not ranges, so each fetch gets its own file named by the UTC fetch time (for example `data/raw/forexfactory/thisweek/20261214T090000Z.json`). A Forex Factory block page is archived too, as `.txt`, so it counts as a fetch for the 5 minute guard.
- **One client per vendor** behind a small interface, so a source can be swapped (for example OANDA to Dukascopy) without touching analysis code.
- **Pure analysis functions** (`reaction_metrics(candles, t0)`) with no I/O, so they're easy to unit-test.

### 6.1 Data model (initial)

| Table | Key columns |
|---|---|
| `event_definitions` | `code` PK, `name`, `currency`, `impact`, `release_time_local`, `release_tz`, `time_verified`, `time_source` (URL that confirms the time), `fred_release_id`, `fred_series_id`, `value_transform` (all nullable, US events only) |
| `event_occurrences` | `id` PK, `event_code` FK, `release_at_utc`, `actual`, `forecast`, `previous`, `unit`, `source`, `fetched_at`. Unique key: (`event_code`, `release_at_utc`). |
| `scheduled_releases` | `event_code` FK, `release_at_utc`, `source`, `fetched_at`. Key: (`event_code`, `release_at_utc`). Future dates only, replaced on every update (section 29). |
| `calendar_snapshots` | `id`, `fetched_at`, `raw_json`. Append-only Forex Factory archive. A fetch is stored only when it differs from the latest snapshot, so re-running gives the same row count until the feed changes. |
| `candles` | (`instrument`, `granularity`, `ts_utc`) PK, `o/h/l/c` mid, `bid_c`, `ask_c`, `volume` (tick count, not traded size), `complete`, `source` |
| `news_items` | `id` PK (vendor id), `published_at_utc`, `headline`, `summary`, `source`, `url`, `category`, `fetched_at`. Inserted once per id; a later fetch of the same item changes nothing, so `fetched_at` is the first time it was seen. |
| `ingest_runs` | `id`, `command`, `finished_at`, `summary`. One row per successful CLI run, so `/api/health` can show when each command last worked (added 14 Dec 2026). |
| `coinbase_moves` | `key` PK, `at_utc`, `kind` (buy, sell, in, out), `usdc`, `gbp`, `fee`, `source`, `imported_at`, `gbp_usd`, `priced_at`. Eddy's own trades (section 40). |
| `reaction_metrics` | (`occurrence_id`, `instrument`) PK, `pips_t1`, `pips_t5`, `pips_t15`, `pips_t60`, `max_up_60`, `max_down_60`, `range_60`, `null_reason` (why a metric is NULL), `computed_at` |
| `outlook_calls` | `week` PK (its Wednesday), `decided_at`, `view`, the figures behind it for each country, `price`, `price_4w`, `price_13w`. A call is stored once and never changed; only the prices are filled in later (section 37). |
| `price_alerts` | `id`, `market`, `direction`, `price` (a level) or `percent` and `window_minutes` (a fast move), `created_at`, `last_hit_at`, `last_price`, `last_sent_at` (section 38) |
| `spike_check` | One row: `checked_to`, and the order waiting now (`set_at`, `normal`, `order_price`; section 39) |
| `spike_trades` | `bought_at` PK, `buy_price`, `target`, `sold_at` (empty while open), `sell_price`, `reached` (section 39) |

**Database (decided 13 Dec 2026):** M0 and M1 need no database server. M1 works in a notebook, and anything stored locally goes in a SQLite file under `data/` (git-ignored). M2 starts by moving to **PostgreSQL 16** in Docker Compose, with Alembic migrations. Keep the SQLAlchemy models portable (no Postgres-only types before M2) so the move is cheap.

### 6.2 Reaction metric definitions
- OANDA stamps each candle with its **start** time (`time` = "the start time of the candlestick", see the v20 Instrument Definitions docs). An M1 candle stamped `s` covers `[s, s+1 min)`, and its close is the last price before `s+1 min`.
- `P(t)` = mid close of the last complete M1 candle with `ts ≤ t − 1 min`, i.e. the last known price at instant `t`.
- Baseline `B = P(T)` = close of the candle stamped `T−1 min`: the last price before the release. Nothing inside the release minute leaks into it.
- `pips_tN = (P(T+N min) − B) / 0.0001` for GBP/USD (and EUR/USD, which has the same pip).
- `max_up_60` / `max_down_60` = highest high / lowest low of the candles stamped in `[T, T+60 min)` (which together cover `(T, T+60]`), relative to `B`, in pips.
- `max_up_60` and `max_down_60` are extremes of the quoted price, often a single wick inside the release minute. Treat them as what the market touched, not as prices a trader could have been filled at (see `docs/m1-findings.md`).
- Worked example, release at 13:30 UTC: `B` = close of the 13:29 candle; `pips_t1` uses the close of the 13:30 candle; `pips_t5` uses the close of the 13:34 candle.
- If no candle exists for a minute (no ticks), use the last earlier close, subject to the gap rule below.
- Gaps (made exact on 14 Dec 2026, same rules as the M1 notebook):
  - `P(t)` is NULL if the candle it would use ended 5 minutes or more before `t` (stale price). If `B` is NULL, every metric is NULL.
  - `max_up_60`, `max_down_60` and `range_60` are NULL if the candles stamped in `[T, T+60 min)` have 5 or more missing minutes in a row.
  - Only complete candles are used. A NULL metric is stored with `null_reason` saying why, for example `5 missing minutes from 13:50 UTC`. It's never filled in.
- `fxlens compute reactions --event CODE` computes these for every release whose hour has finished and upserts one row per release and instrument. Releases with no stored candles are skipped and listed, not stored.

### 6.3 REST API (FastAPI, reads only except paper trading rules, price alerts and imported trades)

| Method | Path | Returns |
|---|---|---|
| GET | `/api/events?pair=GBP_USD` | Every tracked event for the pair, with release count and typical move (section 19) |
| GET | `/api/events/upcoming?days=35&ccy=USD,GBP` | Upcoming events, with official dates further ahead (section 29) |
| GET | `/api/events/{code}/history?limit=8` | Past occurrences plus reaction metrics |
| GET | `/api/events/{code}/paths?limit=12&pair=GBP_USD` | The move minute by minute around past releases (section 31) |
| GET | `/api/events/{code}/spread?limit=24&pair=GBP_USD` | Bid/ask spread around each past release (section 22) |
| GET | `/api/backtest?event=US_CPI&mode=follow&entry=1&exit=60&min_move=5&pair=GBP_USD` | One rule over past releases, after the spread (section 18) |
| GET | `/api/backtest/grid?event=US_CPI&mode=follow&min_move=5&entry=1&entry=5&exit=15&exit=60` | The same rule for every entry and exit time given (section 26) |
| GET | `/api/paper` | Paper trading rules with their records and trades (section 23) |
| POST | `/api/paper/rules` | Save a rule for paper trading (JSON body; section 23) |
| POST | `/api/paper/rules/{id}/stop` | Stop paper trading a rule; its trades are kept |
| DELETE | `/api/paper/rules/{id}` | Delete a stopped rule and its trades (409 while it is running) |
| GET | `/api/paper/spikes` | Pretend trades on Coinbase's price spikes, and the order waiting now (section 39) |
| GET | `/api/price-alerts` | Price alerts, newest first (section 38) |
| POST | `/api/price-alerts` | Save a price alert (JSON body; section 38) |
| DELETE | `/api/price-alerts/{id}` | Delete a price alert |
| GET | `/api/trades` | Eddy's own Coinbase round trips and their totals (section 40) |
| POST | `/api/trades/import` | Store the USDC rows of one Coinbase export (JSON body with the CSV text) |
| DELETE | `/api/trades` | Delete every imported trade |
| GET | `/api/occurrences/{id}/window?before=30&after=120&gran=M1` | Candles plus the release timestamp for the chart |
| GET | `/api/news?ccy=GBP&hours=24` | Headlines |
| GET | `/api/outlook` | The week's lean towards dollars or pounds, its live record and the study's hit rates (section 37) |
| GET | `/api/health` | DB status plus last successful run per ingest command |

OpenAPI docs are generated automatically at `/docs`. Start the API with `fxlens serve` (http://127.0.0.1:8000).

How the endpoints behave (decided 14 Dec 2026):
- The API reads the database and never calls a vendor. The paper trading (section 23), price alert (section 38) and trade import (section 40) endpoints are the only ones that write, so the window endpoint returns an empty candle list until `fxlens ingest prices` has fetched that release.
- `/api/events/upcoming` lists rows from the latest Forex Factory snapshot (with forecast and previous), filtered by `ccy` and `impact` (default `high`). Seeded dates in the range that the snapshot does not cover are added with `source = "seed"`. Forex Factory rows are linked to our event codes by currency and title (`domain/calendar.py`), which gives the click-through from an upcoming event to its history. A row with an unknown title has no event code.
- `/api/events/{code}/history` returns past releases newest first, with `metrics` set once `fxlens compute reactions` has run.
- `/api/news?ccy=GBP` keeps headlines whose headline or summary mentions the currency, by keyword (`domain/news_filter.py`). Finnhub's own tags are too loose for this.
- `/api/health` reads `ingest_runs`, and answers HTTP 503 if the database is down.
- Prices, values and pips are JSON numbers, and times are UTC ISO strings ending in `Z`.

### 6.4 Frontend pages

The frontend lives in `frontend/` (React, Vite, TypeScript, React Router). In development, `npm run dev` serves it on port 5173 and forwards `/api` to `fxlens serve` on port 8000, so no CORS set-up is needed. Every time is shown in UK time (`Europe/London`). The TradingView attribution is met by the chart's `attributionLogo` option plus a page footer with the NOTICE text and a link to tradingview.com. Tests use Vitest and Testing Library, formatting uses Prettier, and CI runs the format check, tests and a type-checked build on Node 24.

1. **This Week**: the next release with a countdown and how the pair usually moves after it, then the event table (UK time, impact, typical move) beside a news feed. Redesigned on 25 Dec 2026, see section 31.
2. **Event Detail**: candlestick chart for one occurrence, release marker, metrics panel, granularity toggle (S5 / M1 / M5). Address `/occurrences/{id}`, and `/events/{code}/latest` opens the newest past release. Axis and labels are in UK time. A dotted line marks the baseline B (M1 only). If no candles are stored for the chosen size, the page shows the `fxlens ingest prices` command to run.
3. **Event History**: last N releases as small multiples plus a summary statistics table. Address `/events/{code}`, reached from the "history" link on This Week (the click-through that marks M4 as done). Shows the last 8, 16 or 24 releases. The summary gives, per horizon, the number of releases with a value, the average, the median, the average size ignoring direction, and how many moved up or down. A "Did the first move hold?" table follows (section 17), then the spread around the release (section 22). Each small chart shows M1 candles from 10 minutes before to 60 minutes after the release and opens Event Detail.
4. **Events** (added 18 Dec 2026, section 19): every tracked event for the pair, with links to its history and to the backtest. Address `/events`.
5. **Backtest** (sections 18, 24 and 26). Address `/backtest`.
6. **Paper trading** (sections 23 and 39). Address `/paper`.
7. **Outlook** (section 37). Address `/outlook`.
8. **Price alerts** (section 38). Address `/alerts`.

---

## 7. Tech stack

**Decided (13 Dec 2026): option A.**

| Layer | Option A (recommended) | Option B |
|---|---|---|
| Backend | **Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Typer CLI, pandas** | Java 21 / Spring Boot 3 |
| DB | SQLite for M0 and M1, PostgreSQL 16 (Docker) from M2 | same |
| Frontend | React + Vite + TypeScript + Lightweight Charts | same |
| Tests | pytest (+ `responses`/`respx` for HTTP mocking) | JUnit 5 |
| Quality | ruff, mypy (optional), pre-commit | Checkstyle/Spotless |
| CI | GitHub Actions: lint and tests on every pull request and on main | same |
| Hosting (added 22 Dec 2026, section 27) | Cloudflare Worker and Access, Vercel (API), Supabase (PostgreSQL), GitHub Actions deploys and updates | not considered |

Why A: the core of this project is time-series wrangling (pandas), and the vendor SDKs and examples are Python-first. Spring Boot is already shown twice on your CV (network monitoring, Taskboard), so Python/FastAPI adds range. Trade-off: less Java practice, and FastAPI conventions are new to learn.

---

## 8. Repository layout (target)

```
fx-event-lens/
├── README.md
├── docs/
│   ├── SPEC.md                ← this file
│   └── adr/                   ← short architecture decision records
├── backend/
│   ├── pyproject.toml
│   ├── src/fxlens/
│   │   ├── cli.py             ← Typer entry point: `fxlens ...`
│   │   ├── config.py          ← reads .env
│   │   ├── sources/           ← oanda.py, fred.py, forexfactory.py, finnhub.py
│   │   ├── domain/            ← models, time handling, reaction metrics (pure)
│   │   ├── db/                ← SQLAlchemy models, repositories
│   │   └── api/               ← FastAPI routers
│   ├── migrations/            ← Alembic
│   └── tests/
├── frontend/
├── seeds/
│   ├── event_definitions.csv
│   ├── fomc_dates.csv
│   ├── fomc_minutes_dates.csv
│   ├── ism_manufacturing_dates.csv, ism_services_dates.csv
│   ├── release_time_exceptions.csv
│   └── boe_mpc_dates.csv
├── notebooks/                 ← exploration only; nothing the app depends on; commit without output
├── hosting/                   ← Cloudflare Worker for the hosted copy (section 27)
├── docker-compose.yml         ← added in M2 (PostgreSQL)
├── .env.example
└── .github/workflows/         ← ci.yml (checks, deploy), update.yml (hosted data), check-updates.yml
```

---

## 9. Milestones

Each milestone becomes a GitHub milestone and each bullet becomes an issue.

| # | Milestone | Deliverables | Done when |
|---|---|---|---|
| **M0** | Foundations | Repo, README, SPEC, `.gitignore`, `.env.example`, Python package skeleton, CI running lint and a smoke test | `pip install -e "backend[dev]"` and `pytest` work locally. CI is green. |
| **M1** | Prove the data (notebook) | Get OANDA M1 candles for one known event (for example the latest US CPI). Plot T−30 to T+120 and compute the metrics by hand. Confirm the release time and timezone handling. | Chart and numbers match a manual check on a public chart. Data caveats are written into `docs/`. |
| **M2** | Ingestion CLI | Docker Compose with PostgreSQL 16 and Alembic migrations, then `fxlens seed`, `fxlens ingest prices`, `fxlens ingest history --event US_CPI`, `fxlens ingest calendar`, `fxlens ingest news`. Idempotent upserts, raw payload archive. | `docker compose up` starts the database. Re-running any command twice gives the same row counts. Unit tests for the time/DST and parsing code. |
| **M3** | Analysis + API | `reaction_metrics` (pure function plus tests), `fxlens compute reactions`, FastAPI endpoints in section 6.3 | Endpoint responses validated by tests. Metrics for 8 past CPI and 8 past FOMC releases. |
| **M4** | Frontend | This Week, Event Detail, Event History pages, with TradingView attribution | Click-through from an upcoming event to its history works. |
| **M5** | Polish + CV | Scheduled ingest (GitHub Actions cron or local cron), README with screenshots, ADRs, a short "what I found" write-up | Fresh clone to running app in 10 minutes or less by following the README. |

M2 is delivered as four PRs: (1) database, migrations and `fxlens seed`; (2) `ingest prices`; (3) `ingest history`; (4) `ingest calendar` and `ingest news`. M2 was finished on 14 Dec 2026.

M3 is delivered as two PRs: (1) `reaction_metrics` and `fxlens compute reactions`; (2) the FastAPI endpoints. M3 was finished on 14 Dec 2026.

M4 is delivered as three PRs, one per page: (1) This Week, with the frontend set-up and CI job; (2) Event Detail; (3) Event History. M4 was finished on 14 Dec 2026.

M5 is delivered as three PRs: (1) `fxlens update` and the Task Scheduler scripts; (2) README screenshots and ADRs; (3) the "what I found" write-up, in `docs/what-i-found.md`. The fresh-clone test was run on 15 Dec 2026 on a MacBook (Apple Silicon), with the tools already installed. It took about 13 to 14 minutes from clone to the pages showing data, so it missed the 10 minute target. Most of that was the first `fxlens update`, which fetched 123 price windows in about 8 to 10 minutes. The problems it found (iCloud hiding venv files, Conda, the Docker CLI path, where `.env` goes) are now covered in the README.

`fxlens update` runs, in order: calendar, news, FRED history (from 40 days before the newest stored release of each US event, or from 1 Jan 2025 for an event with none), UK history from the ONS (section 21, added 18 Dec 2026), forecasts from the stored calendar snapshots (section 20, added 18 Dec 2026), future release dates (section 29, added 24 Dec 2026), M1 prices for past release windows that are not fully stored (no candles, incomplete candles, or candles stopping more than 5 minutes short of either end of the window), then reactions for every event. A failing step is reported and the rest still run; the command exits with code 1 if any step failed. A price window that fails is skipped and retried on the next run, and a calendar fetch refused by the 5 minute guard counts as skipped, not failed. All vendor clients retry a 429, a 5xx or a dropped connection up to 3 times with backoff (added 14 Dec 2026 after OANDA returned a 504 Gateway Timeout on a real run). The default schedule is 09:30, 16:00 and 21:30 UK time, just after the usual price windows of UK data (07:00), US data (13:30) and FOMC decisions (19:00) have finished. Output is appended to `data/logs/update-YYYY-MM.log`. The edge check was added on 14 Dec 2026: on days with two releases (for example a BoE decision at 12:00 and US GDP at 13:30) the earlier window already held part of the later one, so the later window was skipped and its reactions came out NULL. Speed-up added 16 Dec 2026, after the fresh-clone test: price windows are fetched 4 at a time (one connection per thread, inside OANDA's limits of 2 new connections and 100 requests a second) and stored from the main thread, and FRED history takes one request per release date instead of two (a real-time period covering the release day and the day before, with each day's values picked out by the realtime_start and realtime_end on every row). `fxlens update` prints how long each step took, so a slow step can be found from its output. Measured on the MacBook the same day, into an empty database: the first update took 2 min 25 s (history 117 s, prices 16.8 s for 130 windows, sentiment 9.2 s), against about 8 to 10 minutes before. FRED is now the slow step, and it is bounded by FRED's limit of about 120 requests a minute.

---

## 10. Testing strategy
- **Unit:** time conversion (including US/UK DST-mismatch weeks), the metric maths on hand-built candle fixtures, vendor payload parsers (using saved real responses as fixtures).
- **Integration:** tests run against a temporary SQLite database by default, and against Postgres when `TEST_DATABASE_URL` is set. CI runs both, using a Postgres 16 service, and also runs the Alembic migrations, `alembic check` (models and migrations must match) and `fxlens seed` twice. HTTP is mocked. No live API calls in CI.
- **Manual verification:** for a sample of events, compare the computed pip move against a public chart. Record results in `docs/verification.md`.

---

## 11. Risks

| Risk | Impact | Mitigation |
|---|---|---|
| Forex Factory feed changes or blocks | No upcoming forecasts | Source interface. Paid fallback (section 4.1). Keep snapshots. |
| Wrong release times | Wrong charts and metrics | `time_verified` flag. Official calendars. Verification log. |
| OANDA demo data differs from live | Small metric bias | Document it. Optionally cross-check one event against Dukascopy. |
| API key leakage | Account misuse | `.env` git-ignored, pre-commit secret scan, keys never in notebooks. |
| Hosted copy shown to others (OANDA's API agreement forbids disclosing its rates) | Breach of the data licence | Cloudflare Access sign-in, checked again in the Worker. API key on the API. The deploy job fails if either address answers a stranger (section 27). |
| A free plan changes, pauses or runs out | Hosted copy offline | The local set-up does not depend on it. Limits are listed in `docs/hosting.md`. |
| Scope creep (bots, ML) | Never finishes | Non-goals in section 1. v2 backlog only after M5. |

---

## 12. Decisions
1. Repo name and visibility: `EddChi/fx-event-lens`, public, MIT licence (decided 13 Dec 2026).
2. Stack: option A, Python/FastAPI (decided 13 Dec 2026).
3. Database: SQLite for M0 and M1, PostgreSQL from M2 (decided 13 Dec 2026).
4. Live event example: FOMC, the Federal Open Market Committee (decided 13 Dec 2026).
5. Pairs in v1: GBP/USD only (decided 13 Dec 2026). EUR/USD added as a second pair in v2 (decided 16 Dec 2026), see section 15.
6. Scheduled ingest: Windows Task Scheduler on the PC that holds the database, running `fxlens update` through `scripts/run-update.ps1` (decided 14 Dec 2026). Since 22 Dec 2026 the script starts Docker Desktop if it is not running and retries `docker compose up` for up to 5 minutes, as the macOS script does, after PC runs failed on 17 Dec with Docker not running and its data went stale from 18 to 21 Dec. GitHub Actions cron was ruled out because the database is local, so a job on GitHub's servers cannot reach it. (The hosted database of section 27 can be reached, so that copy does use it.) On macOS (added 16 Dec 2026), `scripts/schedule-update-mac.sh` installs a launchd agent (`io.github.eddchi.fx-event-lens.update`, StartCalendarInterval at the same three times) that runs `scripts/run-update.sh`. launchd runs a job missed during sleep when the Mac wakes, and skips one missed while it is shut down (Apple, "Scheduling Timed Jobs").
7. Alerts channel: Telegram bot messages, chosen over email on 15 Dec 2026, because a phone notification is what an alert needs and the Bot API is one HTTPS call with no mail password to store.

8. Headline sentiment model: FinBERT (`ProsusAI/finbert`), chosen on 16 Dec 2026 over the IMDb DistilBERT model, which was trained on film reviews and would misread finance wording such as "cut", "hike" or "fall". A DistilBERT fine-tuned on financial text can be compared later.
9. Paper trading rules are saved with a button on the Backtest page, through the API, rather than by a command only (decided by Eddy on 18 Dec 2026). Saving, stopping and deleting rules are the API's only writes. It accepts a JSON body only, so another web page cannot save or stop a rule through a plain form post, and it listens on 127.0.0.1 only.
10. Hosting (decided 22 Dec 2026): a private copy on free plans, with Cloudflare in front, the API on Vercel and the database on Supabase (Eddy's pick), deployed by GitHub Actions. Free options are used before any paid one (Eddy). See section 27 and ADR 0006.
11. Online alerts (decided by Eddy on 23 Dec 2026): Supabase Cron calls the hosted API every 5 minutes, and the site can change paper trading rules. See section 28 and ADR 0007.

---

## 13. v2: alerts before high-impact releases

The first v2 item, started 15 Dec 2026 after v1 was finished.

- **What:** a Telegram message about 15 minutes before each high-impact USD or GBP release, from the same calendar as the This Week page (the latest Forex Factory snapshot plus seeded dates, without the official dates of section 29).
- **One message per release time.** It lists every high-impact event at that time with its forecast and previous, then, for each tracked event, how GBP/USD moved after its past releases: the median size of the move after 1 and 60 minutes and the median 60 minute range, in pips. Medians of size ignore direction, as in `docs/what-i-found.md`.
- **Never twice.** Each release time is stored in `alerts_sent` once its message has gone. If sending fails, nothing is stored and the next check tries again, as long as the release is still ahead.
- **Commands:** `fxlens alerts check` (one pass, `--dry-run` prints without sending), `fxlens alerts watch` (checks every minute until stopped, printing errors and carrying on), `fxlens alerts test` and `fxlens alerts chat-id` (set-up helpers).
- **Calendar freshness:** if the newest calendar snapshot is more than 6 hours old, a check fetches a new one first, at most once every 30 minutes and within the feed's 5 minute guard. This covers Monday mornings before the first scheduled update.
- **Running it:** `scripts/schedule-alerts.ps1` registers a Task Scheduler task that starts `scripts/run-alerts.ps1` at log on. That script waits for Docker (up to 10 minutes), then runs `fxlens alerts watch`, logging to `data/logs/alerts-YYYY-MM.log`. Alerts only go out while the PC is on, awake and logged in.
- **Running it on macOS** (added 16 Dec 2026): `scripts/schedule-alerts-mac.sh` installs a launchd agent (`io.github.eddchi.fx-event-lens.alerts` in `~/Library/LaunchAgents`) that runs `scripts/run-alerts.sh` at log in and restarts it if it stops, at most once a minute. The script opens Docker Desktop if it is not running, waits for the database the same way, and runs `fxlens alerts watch` under `caffeinate -i`, so the Mac does not idle sleep while it runs, on battery too. Closing the lid still sleeps it, and no alerts go out while it sleeps. `--remove` stops and removes the agent.
- **Online instead** (added 23 Dec 2026): the hosted copy can send the alerts without any computer, see section 28.
- **One machine at a time.** The PC and the Mac each have their own database, so each has its own `alerts_sent`. If both run alerts, every alert arrives twice.
- **Keys:** `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in `.env`. The token is part of every Bot API URL, so error messages only carry Telegram's own description, never the URL.
- **Limits:** times come from Forex Factory and can move; a time changed after the last snapshot is only picked up at the next refresh. If Telegram cannot be reached until after the release, that alert is skipped.
- **Summary after the release** (added 17 Dec 2026): about 62 minutes after each release time that got an alert, a second message gives the GBP/USD move after 1, 5, 15 and 60 minutes, the 60 minute range with its high and low, whether the first move held (same rules as section 17), and, for each tracked event, how the 60 minute move compares with earlier releases (median size and how many were smaller). 62 minutes, because the candle stamped T+59 ends at T+60 and OANDA needs a moment to mark it complete. The candles come straight from OANDA in one request and are not stored; the next `fxlens update` stores the full window as usual. Release times are only those in `alerts_sent`, so a release that was never alerted gets no summary. A summary is skipped once the release is more than 6 hours old, so a machine that was off does not send a pile of stale messages. Sent summaries are recorded in `alerts_sent.summary_sent_at` and `summary` (migration 29a48d0bcf7b); a failed send records nothing and the next check retries. No actual values: the Forex Factory feed has none, and FRED is only read by `fxlens update`. Needs `OANDA_API_TOKEN`; without it the alerts still go out and the summary is skipped with a note.

---

## 14. v2: headline sentiment

Started 16 Dec 2026.

- **What:** each stored headline gets a label (positive, negative or neutral) and the model's probability for it, from FinBERT, a BERT model fine-tuned on the Financial PhraseBank. Only the headline is scored, not the summary.
- **Tone, not direction.** The label describes the headline, not its effect on GBP/USD: a positive US headline often strengthens the dollar, so GBP/USD falls. To make that readable, the API also says which economy a headline is about (US, UK, US and UK, or none), from the same keyword lists used to filter news. This Week shows both as a small tag, for example "UK, negative". It is not a trade signal (section 1 non-goals).
- **Storage:** `news_sentiment` (news_id, model, label, score, computed_at), one row per headline and model, so headlines stay insert-once and another model can be added and compared later.
- **Commands:** `fxlens compute sentiment` scores headlines that have no label yet (`--rescore` does all of them). `fxlens update` runs the same step last, and reports it as skipped, not failed, when the optional install is missing.
- **Optional install:** `pip install -e ".[sentiment]"` adds PyTorch and transformers (a few hundred MB). The model weights (about 440 MB) are downloaded on first use into the Hugging Face cache, outside the repo. The normal install and CI do not need them; tests use a stand-in scorer.
- **Licence:** FinBERT's weights are CC BY-NC-SA 4.0, non-commercial. Fine for this personal project; they are never committed or redistributed here.
- **Limits:** FinBERT was trained on sentences from financial reports and news, not on forex headlines specifically, and has not been checked against hand labels here yet. Treat the tags as a rough guide.

---

## 15. v2: EUR/USD as a second pair

Started 16 Dec 2026. Delivered as one PR: backend and a pair switch in the frontend.

- **Pairs:** listed in `backend/src/fxlens/pairs.py` with the currencies each one follows: GBP/USD follows USD and GBP events, EUR/USD follows USD and EUR events. There are no EUR events yet, so EUR/USD follows the US events only, not the BoE or other UK releases. Both pairs use a pip of 0.0001.
- **Update:** `fxlens update` fetches price windows and computes reactions for every pair, each for the events in its currencies. The reactions line in the output lists each pair separately. This adds about 115 windows to the first load.
- **API:** `/api/events/{code}/history` and `/api/occurrences/{id}/window` take `?pair=` (GBP_USD or EUR_USD, any case, default GBP_USD). Any other value is a 422. For an event outside the pair's currencies (for example the BoE on EUR/USD) the metrics are null and the window is empty.
- **Frontend:** a GBP/USD and EUR/USD switch in the header changes every page. This Week lists the high-impact events and headlines of the pair's two currencies (USD and GBP, or USD and EUR); EUR calendar rows have no history link, since no EUR events are tracked yet. The news keyword filter gained EUR words (euro, eurozone, ECB, Lagarde, Bund, German and so on), and the region tag can now say "Eurozone". The choice is kept in the browser (localStorage), so it survives a reload. For an event outside the chosen pair's currencies, Event History and Event Detail say so and point to the other pair instead of showing empty tables.
- **Unchanged:** alerts quote GBP/USD moves only. News filtering and sentiment do not depend on the pair.
- **Not included:** ECB decisions and eurozone data (CPI, PMIs). They would need release dates and first-print actuals from a source the tool does not use yet. A possible later step.

---

## 16. v2: UI redesign

Started 16 Dec 2026 from a design brief by the owner: dark, dense and data-first, in the spirit of TradingView. Section 31 replaces parts of it: the font, the palette, the impact badges and the layout of This Week.

- **Design tokens:** every colour, size and font is a CSS variable in `frontend/src/styles/tokens.css`. One accent colour (blue) plus neutrals; red, orange and yellow only for impact levels, green and red for up and down. Text colours were checked for WCAG AA against the three background shades.
- **Meaning never by colour alone:** impact badges show the word and 3, 2 or 1 bars; pip values carry a + or - sign; sentiment tags keep their word; the next event is labelled "Next".
- **Type and spacing:** the system sans-serif (no font package), tabular figures for numbers, a 12/14/16/20/24 px scale, and a 4/8 px spacing scale.
- **Structure:** CSS Modules (built into Vite) with small single-purpose components in `frontend/src/components/`. Every data view goes through `DataState`, which shows a skeleton while loading, a message with the command to run when empty, and an error with a "Try again" button.
- **Responsive:** checked at 375, 768 and 1440 px. Events and headlines sit side by side from 1024 px; below 640 px each event becomes a small card; wide history tables scroll sideways inside a focusable region.
- **Accessibility:** semantic landmarks and tables (captions, row and column headers), a skip link, keyboard-operable toggle groups with aria-pressed, and a visible 2 px focus ring.
- **Linting:** oxlint (`npm run lint`, also in CI) with the TypeScript, React, React hooks, jsx-a11y and import rules. ESLint was the first choice, but typescript-eslint does not support TypeScript 7 yet (its peer range ends below 6.1), so oxlint, which has no TypeScript dependency, was used instead. Two rules are off: jsx-a11y prefer-tag-over-role (ARIA roles such as group and status on a div are the standard pattern here) and import no-unassigned-import (the global stylesheet import).
- **No sample-data mode:** the pages always read the real API. Sample data lives in the tests, and screenshots were taken against a throwaway database filled with made-up prices.

## 17. v2: did the first move hold?

Started 17 Dec 2026. Event History gains a table that answers a common news-trading question: after a release, does the first move keep going, fade, or reverse?

- **First move:** the close 1 minute after the release against the price just before it (pips_t1), or 5 minutes (pips_t5) with a toggle, since some events have a quiet first minute. It uses closes, not wicks: M1 candles do not say whether the high or the low came first inside the release minute, and the M1 check showed the release-minute wick was not a tradeable price (docs/m1-findings.md).
- **No clear first move:** a first move under 5 pips. That is about the spread at release time (4.6 pips at 10 Dec 2026 CPI), so a smaller move is treated as noise.
- **Outcome at 15 and 60 minutes:** kept going (same direction and at least as far), gave some back (same direction but smaller), or reversed (back to or past the price before the release, including exactly back to it).
- **Display:** per horizon, the number of releases with a clear first move and how many of them kept going, gave some back or reversed, with percentages of the clear ones; plus the count with no clear first move. The release table gets a column with each release's outcome by 60 minutes. A release with a missing value is left out.
- **No backend change:** computed in the browser from the reaction metrics the history endpoint already returns, like the summary table, over the releases shown (last 8, 16 or 24). With so few releases one more or less moves a percentage a lot; the page says so.
- **Check:** 10 Dec 2026 US CPI (pips_t1 -9.1, pips_t60 -43.7) comes out as kept going, which is a unit test.

## 18. v2: backtest with real spreads

Started 18 Dec 2026. Answers the question the project builds towards: after paying the spread, would a simple rule have made money on past releases? It is a test on stored history only and places no orders.

- **The rule:** wait `entry` minutes after the release (1 by default). If the mid price has moved at least `min_move` pips from the baseline (5 by default, as in section 17), trade in that direction (`follow`) or against it (`fade`). Close `exit` minutes after the release (60 by default, at most 120 because stored windows end there).
- **Prices:** the same rules as the reaction metrics (section 6.2): the price at instant t is the close of the newest candle stamped at or before t - 1 min, stale after 5 minutes; the baseline is the mid price at the release.
- **Costs:** a long buys at the ask and sells at the bid; a short sells at the bid and buys back at the ask. These are the bid and ask closes OANDA returns with each M1 candle (price=MBA), so the spread at entry and at exit is paid in full. Results are reported both before costs (mid to mid) and after, with the average cost per trade.
- **Not modelled:** slippage beyond the candle close, a delay before the order fills, stop losses (they need bid and ask highs and lows, which are not stored), position size and money. OANDA practice account prices may differ from a live account; this has not been checked.
- **Counting:** one trade per release time, so two events at the same minute (for example retail sales and CPI) count once. Releases with no stored candles are reported and left out; releases whose exit time has not passed are skipped. No trade when the baseline or a price is missing or stale, or when bid or ask is missing.
- **Command:** `fxlens backtest --event US_CPI --entry 1 --exit 60 --mode follow --min-move 5 --pair GBP_USD`. `--event` can be repeated; without it, every event in the pair's currencies is used. Prints each release (side, move at entry, pips before and after costs) and a summary: trades, wins, net total, average, median, best, worst, and the average spread cost. Read-only.
- **Caution:** with 8 to 24 releases per event, a result can swing on one or two trades. A rule that looks good on one event and one set of minutes is likely to be fitted to noise; try neighbouring settings before trusting it.
- **Could it be luck?** The summary includes a t-score: the average net result divided by its standard error (sample standard deviation over the square root of the number of trades), shown when there are at least 3 trades. Under about 2 in size, the average could well be luck. It is a rough guide only: trades are not independent of the settings chosen, and trying many settings on the same releases makes a high score more likely by chance. First real run (18 Dec 2026, US CPI, fade, entry 1, exit 60): 22 trades, average +3.6 pips, t-score 0.84.
- **Backtest page** (`/backtest`, linked from the header): pick the event (or all events of the pair), follow or fade, entry after 1, 2, 5 or 10 minutes, exit after 15, 30, 60 or 120 minutes, and a minimum move of 3, 5 or 10 pips. The choices are kept in the address, so a result can be bookmarked; switching pair drops an event chosen for the other pair. Shows the summary (trades, wins, net total, average, median, best and worst, average before costs, spread paid per trade, t-score) and every release, newest first, with the reason when no trade was taken. It calls `GET /api/backtest` (same query parameters as the command, `exit` instead of `--exit`), which computes on each request and writes nothing.

## 19. v2: USD side view and navigation

Started 18 Dec 2026. Eddy holds USD (USDC) against GBP, so a fall in GBP/USD is a gain for him. The pages showed every move from the GBP side only, and the only ways between pages were the This Week links.

- **Side switch** in the header: "GBP side" (default) or "USD side" ("EUR side" or "USD side" on EUR/USD). The choice is kept in localStorage under `fxlens.flipped` (`1` or `0`), beside the pair choice, so it survives a reload. It changes the display only: the database, the API and the Telegram messages stay in the pair as quoted.
- **What flips on the USD side:** every pip move changes sign and colour (a GBP/USD fall shows as a green gain); the "Highest in 60 min" and "Lowest in 60 min" rows swap (the GBP/USD low is the USD/GBP high); the up and down counts in the summary swap; charts show 1 / price, with each candle's high and low swapped, and the baseline line too; labels read USD/GBP. Range is a size, so it does not change.
- **What does not flip:** pip sizes. They stay in pips of the pair as quoted, because one GBP/USD pip is not one USD/GBP pip (at 1.30, one GBP/USD pip is about 0.59 USD/GBP pips). The pages say "Moves in GBP/USD pips, signs flipped for the USD side" so this is not hidden. Backtest results are profit or loss of the trade, so they keep their sign; only the Buy and Sell labels change to read from the chosen side.
- **Header navigation:** This week, Events and Backtest on every page, with the pair and side switches beside them. On narrow screens the switches wrap onto a second row.
- **Events page** (`/events`): one row per tracked event in the pair's currencies (USD first, then GBP or EUR, by name): impact, number of stored past releases, date of the last one, typical move (median size after 60 minutes, ignoring direction) and typical range (median 60-minute range), both over the releases that have reaction metrics. The name opens Event History when there is at least one release; a Backtest link opens the backtest page with that event chosen. It calls `GET /api/events?pair=`, which reads only, counts releases up to now and rounds medians to 0.1 pip.
- **Previous and next release** on Event Detail: links to the older and newer release of the same event (with its UK date and time), from the event's history list. The newest release has no "Next" link and the oldest no "Previous".

## 20. v2: past releases pop-out

Started 18 Dec 2026, after Eddy liked the graph pop-out on Forex Factory's calendar. The aim is to see, before a release, how the same event's past releases came in against forecast and how GBP/USD moved afterwards.

- **Data we have:** actuals for the US data releases from FRED (section 4.1), stored as computed from index levels (CPI 0.27). No actuals for rate decisions or UK data yet. Forecasts: none in the past, because consensus history is a paid dataset (section 4.2, item 3). Eddy chose on 18 Dec 2026 to start collecting forecasts from the free weekly feed rather than pay for a history now; a paid source can be added later without changing the pop-out.
- **Collecting forecasts** (`fxlens compute forecasts`, also a step of `fxlens update` after FRED history): each tracked event has one headline line in the feed, the one whose figure matches the stored actual (`domain/calendar.py` HEADLINE_TITLES): CPI m/m for US_CPI, Non-Farm Employment Change for US_NFP, Core PCE Price Index m/m, Advance GDP q/q, Retail Sales m/m, Federal Funds Rate, Official Bank Rate, UK CPI y/y, GDP m/m and Unemployment Rate (titles not yet seen in a real snapshot follow Forex Factory's usual naming and should be checked when they first appear). The forecast saved on a release is the one in the newest snapshot fetched before the release time; later snapshots are ignored. Figures are read as written ("0.3%" is 0.3, "50K" is 50 thousand jobs, "1.2M" is 1200); anything else ("5-0-4", "<0.1%") is skipped. Every run replays all stored snapshots, so it is idempotent, and a forecast for a US release that FRED has not added yet is applied on a later run. The command only reads and writes the local database.
- **Published actual and surprise:** `/api/events/{code}/history` adds `actual_published` (the actual rounded as the agency publishes it: 1 dp for percentages, whole thousands for payrolls, so 0.27 shows as 0.3) and `surprise` (published actual minus forecast, null when either is missing).
- **Pop-out:** a "Past releases" button beside each tracked event on the Events page, and each tracked row on This Week (section 31), opens a dialog with the last 24 releases: a bar chart of the actual with the forecast as a tick (only when the event has either), a second bar chart of the pair's move after 60 minutes (green up, red down, following the side switch of section 19), and a table with the release time (links to Event Detail), actual, forecast, surprise and the moves after 1 and 60 minutes. Two charts rather than one with two scales, because a percentage and a pip count do not share an axis. Escape or the Close button closes it. Notes in the dialog say when no actuals or forecasts are stored, and that whether a higher figure is good for the currency depends on the event.
- **Caution:** with forecasts only from mid-December 2026, the surprise column is nearly empty for months. Until then the pop-out shows the size and direction of past moves, not what drove them.
- **Past forecasts, checked 27 Dec 2026:** the online database holds 5 releases with a forecast, so surprise analysis cannot start from the free feed for a year or more. MetaTrader 5's free calendar is ruled out: its forecasts are not the market's (US CPI m/m on 11 Sep 2026: 0.0% there, 0.4% on Forex Factory; 14 Jul 2026: 0.5% against -0.1%). Forex Factory's own past pages and the scraped copies of them are ruled out by its terms. The cheapest licensed source found is Finance Calendar, US$9.99 for a month with 10 years of forecasts for 26 US series and none for the UK. Its figures have not been checked yet, and it says older ones may not be proven to date from before the release.
- **Later:** UK actuals (ONS), and actuals for rate decisions, so UK events and the BoE also get the actual-against-forecast chart.

## 21. v2: UK data releases from the ONS

Started 18 Dec 2026 (Eddy's pick). Until then UK data events (CPI, labour market, GDP) had no stored releases, so they had no reactions, no history and nowhere for their forecasts to go (section 20). UK retail sales is added as a fourth UK data event (`UK_RETAIL`); Forex Factory rates it medium, so it gets no Telegram alert.

- **Source:** the ONS API, free and with no key. `GET https://api.beta.ons.gov.uk/v1/search/releases` (query, `release-type=type-published`, `fromDate`, `toDate`, `limit=1000`) gives each bulletin's title and exact release time in UTC. `GET https://api.beta.ons.gov.uk/v1/data?uri=<time series>` gives the series as JSON (`months` rows with `date` such as "2026 NOV" and `value`). This replaces the website's `/data` links, which ONS is retiring. Both responses are archived under `data/raw/ons/`.
- **Series** (`sources/ons.py` ONS_EVENTS, checked on the ONS site on 18 Dec 2026): `UK_CPI` D7G7 (CPI annual rate, dataset MM23), `UK_LABOUR` MGSX (unemployment rate 16+, seasonally adjusted, LMS), `UK_GDP` ECYX (monthly GDP growth on the previous month, MGDP), `UK_RETAIL` J5EC (retail sales volume including fuel, seasonally adjusted, growth on the previous month, DRSI). These are the figures on each event's Forex Factory headline line (section 20). Checked against Eddy's Forex Factory screenshot of the week of 14 Dec 2026: CPI November 3.6, unemployment 4.7 (previous 4.6), retail sales November 0.3.
- **Matching a bulletin to a month:** titles end in "<Month> <Year>" and are matched ignoring case, spacing and the colon, because real titles vary ("UK Labour Market January 2025", "UK labour market: April 2025", "Retail Sales; Great Britain: June 2025", "Retail Sales, Great Britain, July 2026 time series"). A semicolon counts as a comma, and the month may follow a colon, a comma or nothing. The first real run (18 Dec 2026) found only 15 of 24 retail sales releases because of the semicolon titles; fixed the same day. A release with "time series" in the title, published at the same moment, counts as the same release; for the labour market it is the reliable one, because some months' bulletins are missing from the search. Other releases that the search words also find (producer prices, regional labour data) are dropped by their title. For CPI, GDP and retail sales the figure is for the month in the title. The labour market figure is a rolling three months stored under its middle month, so the December bulletin (August to October) uses row SEP: the title month minus 3.
- **Release time:** the time the ONS calendar gives (07:00 UK, written as 06:00Z in summer), not a fixed time from the seeds.
- **Revisions:** the API gives the latest published values. A release is stored once, and its actual, once set, is never overwritten, so releases fetched on the day (the scheduled update at 09:30 runs after the 07:00 release) keep the first published figure. Releases loaded by the first backfill get the value as published on that day: CPI is not revised, the unemployment rate rarely is, but monthly GDP and retail sales often are, so their older actuals can differ from what was announced at the time. A release whose figure is not out yet is stored with an empty actual and filled on a later run.
- **Older bulletins** (28 Dec 2026, for section 34): in 2017 the titles read "UK consumer price inflation: Dec 2016", "UK labour market statistics: Sept 2017" and "Retail sales in Great Britain: Mar 2017", so those and short month names count too. The figures came out at 09:30 until ONS moved them to 07:00 on 25 March 2020. Its calendar still says 09:30 for the first two of ours after that (CPI on 25 March, retail sales on 26 March), so `sources/ons.py` corrects them. The search is asked one year at a time, because ten years of GDP titles pass its limit of 1000. For a period without any release it answers `null` instead of an empty list, which stopped the update of 28 Dec 2026 at 17:41 until the code allowed for it. Since then an answer in an unexpected shape fails only its own step.
- **Commands:** `fxlens ingest ons --event UK_CPI --since 2025-01-01`. `fxlens update` runs it for all four events as the "uk history" step, after FRED history and before forecasts, prices and reactions, so the new releases get their forecasts, price windows and reactions in the same run. It starts from 1 Jan 2025 for an event with no releases, otherwise 40 days before the newest.
- **Not covered:** wages (Average Earnings Index) are on the same labour market release but only the unemployment rate is stored as its actual.

## 22. v2: spread at release

Started 18 Dec 2026 (Eddy's pick). The question is when it is sensible to get in: how wide the bid/ask spread gets around a release, and how long it takes to settle. The M1 check showed the idea (m1-findings.md: 0.3 to 0.5 pips before 10 Dec CPI, 4.6 pips at the close of the 13:29 candle, back to 0.5 a minute later).

- **What is measured:** ask minus bid in pips of the pair, from the stored M1 bid and ask closes (OANDA practice prices). The spread at a minute uses the same rule as the reactions and the backtest: the newest candle stamped at or before t minus 1 minute, none if it is 5 minutes or more old. So "T" is the close of the candle just before the release and "T+1" the close of the first minute after it.
- **Per release** (`domain/spread.py`):
  - **Usual:** the median spread from T-29 to T-5, before any widening ahead of the release.
  - **Just before:** the spread at T.
  - **At T+1, T+5, T+15:** the spread at those minutes.
  - **Widest:** the widest spread from T+1 to T+15, and the minute it was seen.
  - **Back to usual:** the first minute from T+1 at which the spread is at most 1.25 times usual, if that happens by T+60; otherwise "not by T+60".
- **Across releases:** the usual spread, widest spread and back-to-usual minutes are medians over releases that have a usual spread; releases still wide at T+60 are counted, not averaged. Per minute from T-10 to T+30, the median and the widest spread across releases.
- **Caution:** only minute closes are stored, so the spread inside a minute (often the first seconds after a release) can be much wider than any figure shown. Practice account spreads may differ from a live account or another broker. It describes cost, not direction.
- **API:** `GET /api/events/{code}/spread?limit=24&pair=GBP_USD` reads only. It uses the latest `limit` releases whose T+60 has passed, newest first; 404 for an unknown event, and an empty result when the event's currency is not in the pair.
- **Page:** a "Spread around the release" panel on Event History, following the page's Last 8, 16 or 24 choice and the pair switch: a sentence with the typical figures, a chart of the median and widest spread from T-10 to T+30 with the usual level dashed, and a table per release linking to Event Detail. The side switch (section 19) does not change it, because a spread is a size.

## 23. v2: paper trading

Started 18 Dec 2026 (Eddy's pick). A backtest (section 18) shows how a rule did on past releases, but with 8 to 24 releases a good result can be luck, and choosing the best settings from many tries makes that more likely. Paper trading tests a saved rule on new releases only: the honest check. No order is ever placed.

- **A rule** is the backtest's rule for one event and one pair: follow or fade, entry and exit minutes, minimum move. Saved with the "Paper trade this rule" button on the Backtest page (it needs one event chosen) or `fxlens paper add --event US_CPI --mode fade --entry 1 --exit 60 --min-move 5 --pair GBP_USD`. Saving the same rule twice keeps the first. `fxlens paper list` shows every rule with its record; `fxlens paper stop <id>` stops one, keeping its trades (a stopped rule saved again starts a new record). `fxlens paper delete <id>` deletes a stopped rule and its trades for good; a running rule must be stopped first, so a record is never lost by one click (added 19 Dec 2026 at Eddy's request). Each rule's settings are fixed: to compare exits, save one rule per exit.
- **Which releases count:** releases of the rule's event after the moment it was saved, found the same way as on This Week (the newest Forex Factory snapshot plus stored releases), one result per release time.
- **When:** `fxlens alerts check` and `watch` run a paper trading pass after the alerts and summaries, so on the alerts machine each result is worked out about 2 minutes after the exit minute (the exit candle must be complete). Prices come straight from OANDA (M1 with bid and ask); without an OANDA token, from stored candles, which `fxlens update` fills. A release with no candles yet, or no complete exit candle, is left for the next pass.
- **Result:** the same simulation as the backtest (`domain/backtest.py` simulate), so a long buys at the ask and sells at the bid. A release where the rule takes no trade (move too small, a price missing) is stored too, with the reason. Stored in `paper_trades` (rule, release time, side, move at entry, entry and exit prices, pips before and after costs, reason, recorded and sent times; migration b9a019dd92d5); rules in `paper_rules`.
- **Telegram:** one message per release time, covering every rule with that release: what the rule did (move at entry, prices, result after and before the spread) and its record so far (trades, releases, wins, net and average pips). A result recorded more than 6 hours after its exit (the machine was off) is stored without a message, so old results do not arrive in a pile. A failed send records nothing, so the next pass retries.
- **One machine:** (section 28 moves this to the website.) Each machine has its own database. Save rules on the machine that runs `fxlens alerts watch` (the Mac, section 13). To have them on the other machine too, see section 25.
- **Page** (`/paper`, in the header): each rule, watched ones first, with its settings, when it started, the record (as on the Backtest page, t-score included) and every release newest first. Links to the event's history and to the Backtest page with the same settings. "Stop" asks once before stopping; a stopped rule has "Delete" instead, which also asks once. Sides read from the chosen side (section 19), like the Backtest page.
- **Caution:** with a few releases a month per event, a meaningful record takes months. The t-score (section 18) applies here too.

## 24. v2: always buy or sell USD

Started 19 Dec 2026 (Eddy's pick). Eddy's own habit is to convert GBP to USDC around a release and sell back after USD rises, which is a sell of GBP/USD whatever the first move does. Follow and fade (section 18) pick the direction from the first move, so they could not test it.

- **Modes:** `buy_usd` always buys USD (sells GBP/USD or EUR/USD), `sell_usd` always sells it (buys the pair). Both pairs are quoted in USD, so buying USD is always a short of the pair. The minimum move is not used and is stored as 0.
- **Entry before the release:** these modes can enter from 20 minutes before the release (`entry` -20) up to just before the exit. Entry 0 means the last price before the release (the close of the candle that ends at T). The stored price windows start 30 minutes before each release, so -20 leaves room. Follow and fade still need an entry of 1 or more, because they need the first move.
- **Costs and prices:** unchanged: a short sells at the bid and buys back at the ask, using the candle closes as in section 18. Entering just before a release often pays a wide spread (section 22), and the backtest includes it.
- **Where:** the Backtest page has four choices (Follow, Fade, Buy USD, Sell USD); for Buy USD and Sell USD the entry choices are T-10, T-5, T-1, T, T+1 and T+5 and the minimum move control is hidden. The sentence under the controls says the rule in full. `fxlens backtest --mode buy_usd --entry -5`, `GET /api/backtest?mode=buy_usd&entry=-5`, and paper trading (section 23) accept the same. Paper trading messages read "buy USD at T-1" and "Sold GBP/USD at ... (bid) at T-1", and the Paper trading page leaves out the move-at-entry column for these rules.
- **Reading results on the USD side:** the trade result is profit or loss of the trade, so it keeps its sign on either side; only the Buy and Sell labels change (section 19).

## 25. v2: paper trading rules on both computers

Started 21 Dec 2026 (Eddy's pick): the paper trading rules and results were only on the Mac, which runs the alerts, and Eddy wanted to see them on the PC too.

- **How:** a rule's results depend only on its settings, its start time and OANDA's prices, so a second machine with the same rules works out the same trades. Only the rules are copied, never the trades.
- **Export:** `fxlens paper export [file]` writes every rule, running or stopped, with its start and stop times, to `data/paper-rules.json` (git-ignored) or the file given. JSON: `version` 1, `exported_at`, and `rules` (event, pair, mode, entry, exit, min_move, created_at, stopped_at; times in UTC ending in `Z`). Copy the file to the other computer any way you like (it is not secret, but it is kept out of the public repo).
- **Import:** `fxlens paper import [file]` adds the rules this machine does not have, keeping their start and stop times. A rule is the same when its settings and start time match; importing twice changes nothing, and a rule stopped on the other machine is stopped here too. Nothing is deleted, so a rule deleted on one machine is deleted on the other by hand. Rules with an unknown event (run `fxlens seed`) or a pair the event does not move are listed and left out.
- **Filling in the trades:** `fxlens update` has a last step, "paper", that records results from stored candles without sending anything, for releases whose exit is more than 6 hours ago. So on the PC the trades appear after the next update once they are 6 hours old. On the Mac the alerts job has already recorded and announced them by then, so the step finds nothing to do and no message is ever sent twice.
- **Why not one shared database:** the PC could read the Mac's database over the home network, but only while the Mac is on, awake and on the same network, and the database would have to listen beyond the Mac itself. Copying the rules works with either machine off.

## 26. v2: entry and exit grid, and the few-trades warning

Started 22 Dec 2026 (Eddy's pick): a way to see which entry and exit times work best for a rule, instead of trying them one at a time.

- **Grid:** the Backtest page has an "Other entry and exit times" panel beside the result. Rows are the page's entry choices (1, 2, 5 and 10 minutes for Follow and Fade; T-10, T-5, T-1, T, T+1 and T+5 for Buy USD and Sell USD) and columns its exit choices (T+15, T+30, T+60, T+120). The event, mode and minimum move are the ones chosen above. Each cell shows the average result per trade after the spread, the number of trades and the t-score. Clicking a cell picks its entry and exit, which loads its result and trades; the grid itself does not reload. The chosen cell is outlined.
- **Colour:** a cell is tinted green or red by the sign of its average only when it has at least 10 trades. Cells with fewer trades stay grey with muted text, so a lucky handful of releases does not stand out.
- **Picking the best cell:** the note under the grid says that with 16 or 24 cells to choose from, one or two can look good by luck alone, so the best cell overstates what to expect, and that a block of neighbouring cells that agree is a better sign than one bright cell. Paper trading (section 23) is the honest test of a cell picked this way.
- **API:** `GET /api/backtest/grid` takes the same `event`, `mode`, `min_move` and `pair` as `/api/backtest`, plus `entry` and `exit` repeated once per row and column (at most 12 of each). It returns `entries`, `exits` and `cells` (entry, exit and the same summary as `/api/backtest`, or no summary when the entry is not before the exit). Each cell's numbers are exactly what `/api/backtest` gives for that entry and exit: the prices of each release are read once for the widest window, and each rule only sees its own window.
- **Few-trades warning:** on the Backtest and Paper trading pages, "Could it be luck?" says "Only N trades, too few to judge whatever the t-score" when a result has fewer than 10 trades (and at least 3, the minimum for a t-score). Added after a UK CPI backtest showed a t-score of 3.11 from 5 trades.

## 27. v2: hosted copy, continuous deployment

Started 22 Dec 2026 (Eddy's ask): CI through GitHub workflows, with Cloudflare and whatever else is needed to host the app. Set-up steps, limits and fixes are in `docs/hosting.md`; the options compared are in ADR 0006.

- **Parts:** a Cloudflare Worker (`hosting/`) serves the built frontend and passes `/api` to the FastAPI app on Vercel (`backend/index.py`, `backend/vercel.json`, London region), which reads a Supabase PostgreSQL database through its transaction pooler. All on free plans.
- **Private:** OANDA's API agreement for Europe forbids disclosing its rates to anyone else, so nothing is public. Cloudflare Access asks for a sign-in, and the Worker verifies the signed token (signature, issuer, audience, expiry) on every request, pages included. Without the Access settings it refuses everyone. The API's own address is public, so `fxlens.api.hosted` refuses any request without the `x-fxlens-key` header and does not start if `FXLENS_API_KEY` is missing. `fxlens serve` is unchanged and needs no key.
- **Changes:** until 23 Dec 2026 the Worker accepted only GET and HEAD on `/api`. It now also passes on changes to paper trading rules (section 28). `scripts/copy-db-to-hosted.sh` replaces the hosted data with the local database, in one transaction, after showing both row counts and asking.
- **CI (`ci.yml`):** the backend and frontend checks as before, plus a `hosting` job (format, types, tests, a Worker build that deploys nothing, script syntax). A newer push to a pull request cancels the older run.
- **Deploy (`ci.yml`, job `deploy`):** runs only on `main`, only when all three check jobs passed, and only when the repository variable `HOSTING_ENABLED` is `true`. It can also be run by hand (Actions, CI, Run workflow). In order: build the frontend, `alembic upgrade head` and `fxlens seed` on Supabase, the API to Vercel, the site to Cloudflare, then `scripts/check-hosted.sh`. That check fails the run unless the API answers with the key, and both addresses refuse without a key or sign-in. Migrations run before the new code is live, so a migration must also work with the code it replaces.
- **Data (`update.yml`):** `fxlens update` at 09:37, 16:37 and 21:37 UK time, started by Supabase Cron since 24 Dec 2026 (section 28), and by hand. It exits with an error if any step fails, so GitHub sends an email. The raw vendor files are not kept, but calendar snapshots are in the database. The 5 minute calendar guard reads those files, so it does not cover this job; three runs a day stay well inside the feed's limit. The sentiment step is skipped there and runs as a second job, `headline-tags`, so that installing PyTorch and FinBERT never delays or breaks the data (added 24 Dec 2026; until then headlines newer than the copy from the Mac had no tag online).
- **Secrets:** in the GitHub environment `production`, limited to `main`. Pull requests cannot read them.
- **Database connection:** on port 6543 (the transaction pooler) prepared statements are turned off, as Supabase asks, and pooled connections are checked before use.
- **Checked on 23 Dec 2026:** the first deploy, the sign-in (strangers are sent to the sign-in page), the copy from the Mac (244 releases, 49,974 candles, 8 paper rules) and one update started by hand. Every step passed in 408 seconds, and Forex Factory answers GitHub's servers.
- **Checked later:** an update started by GitHub's own schedule fetched new OANDA prices on 23 Dec 2026, but it began at 16:49. The next night's 21:37 run began at 01:51.

## 28. v2: alerts and paper trading online

Started 23 Dec 2026 (Eddy's pick), so that messages no longer depend on the Mac being awake. The timers compared are in ADR 0007; the set-up steps are in `docs/hosting.md`.

- **Timer:** Supabase Cron calls `POST /api/jobs/alerts` on the hosted API every 5 minutes (`hosting/supabase/start-alerts.sql`). The API key it sends is in Supabase Vault. Only `fxlens.api.hosted` has this address, it needs the same key as everything else, and the Worker does not pass it on.
- **One call** does what one pass of `fxlens alerts watch` does, with the same code: alerts, summaries, paper trading, price alerts (live mode only), pretend spike trades. If one part fails, the others still run, the answer is a 500 that names the part, and the next call tries again. Errors carry a type or Telegram's own description, never an address or a key.
- **Times:** releases are nearly always on a multiple of 5 minutes, so the alert goes out about 15 minutes before. The lead time is 16 minutes, so that a call a moment early still sees the release. Summaries and paper trading results come up to 5 minutes later than from a computer that checks every minute.
- **Never twice:** the `alerts_sent` and `paper_trades` records work as before, and a PostgreSQL advisory lock makes a call do nothing while an earlier one is still working.
- **Silent and live:** the body `{"send": false}` records everything as usual, times included, but sends nothing. That is how the timer starts, so its `alerts_sent.sent_at` can be compared with the Mac's. `hosting/supabase/go-live.sql` switches to `true`. Nothing recorded in silent mode is sent again. In silent mode the "sent" times mean "would have been sent".
- **Calendar:** nothing stays on disk between calls, so the guard reads `ingest_runs`: fetch when nothing has fetched for 6 hours, trying at most every 30 minutes. A calendar more than 24 hours old counts as an error, because releases could be missing from it.
- **Rules on the site:** the Worker passes on saving, stopping and deleting paper trading rules, saving and deleting price alerts (section 38), and nothing else that changes data. It refuses a change whose `Origin` header is not the site itself, so another web page cannot use a signed-in browser.
- **One home for the rules:** once live, the hosted database has the newest rules and trades. `scripts/copy-db-to-hosted.sh` then refuses to replace them unless given `--replace-live`. Rules saved on a computer are not seen by the online alerts.
- **If it stops:** each pass without errors replaces one `timed alerts` row in `ingest_runs`. `fxlens alerts status` fails when that row is more than 30 minutes old, and the `check-updates.yml` workflow runs it when the repository variable `ALERTS_ONLINE` is `true`, so GitHub sends an email.
- **Data updates** (added 24 Dec 2026, Eddy's pick): the same timer starts `update.yml` through GitHub's API at 09:37, 16:37 and 21:37 UK time (`hosting/supabase/start-updates.sql`), because GitHub's own schedule was hours late. The timer runs in UTC, so it wakes at both the winter and summer hour and only acts at the right one. The work stays on GitHub and uses no Vercel time. The token is in Supabase Vault and can only manage this repository's Actions.
- **If the updates stop:** the timer cannot report its own death, so `check-updates.yml` runs on GitHub's schedule three times a day, where lateness does not matter. `fxlens update-status` fails when the last update is more than 14 hours old (the longest normal gap is 12). It is a separate workflow because GitHub turns off a scheduled one after 60 days without repo activity, which must not stop the updates.
- **Checked on 24 Dec 2026:** in the first 20 hours of silent mode all 236 checks ran, at most 0.6 seconds late, and the API used 35 seconds of CPU in total, visits included. Prices come from OANDA to Vercel.
- **Live since 30 Dec 2026, 23:58 UK time.** The Mac's alerts are switched off. For the FOMC minutes at 19:00 that day the silent copy recorded the alert at 18:45:02 and the summary at 20:05:00. They could not be compared with the Mac's, because the MacBook was closed and sent nothing. The first real message, a test price alert, arrived at 00:10 on 31 Dec, and `fxlens alerts status` passed on GitHub.
- **Changing the key:** `hosting/supabase/change-key.sql` replaces the key in Vault without touching the timer or its mode, and refuses anything that is not 64 hexadecimal characters. The steps are in `docs/hosting.md`. The shared key was replaced this way before going live.
- **Not verified yet:** a release alert sent live (the first is due on 5 Jan 2027), and whether Forex Factory answers Vercel's servers. The three updates a day fetch the calendar too, so the alerts do not depend on it.

## 29. v2: coming up, week by week

Started 24 Dec 2026 (Eddy's idea), after This Week showed only "No events in the next 7 days" from midweek before Christmas. The free Forex Factory feed covers the current week only, so the page now looks further ahead with other sources.

- **What:** This Week lists five weeks, Monday to Sunday in UK time, under headings such as "This Week: Dec 28 - Jan 3", "Next Week: Jan 4 - Jan 10" and "Jan 11 27 - Jan 17 27" (Eddy's ask and date format, 29 Dec 2026). This week and the next are always there and say so when they are empty, the later weeks only when they have events. Until then the official dates showed only when the calendar had nothing left, so most weeks ended after a row or two.
- **Two sources, one list:** the weekly calendar for the days it covers, with forecasts, and official dates for the rest. An official date within 3 days of a release the calendar has for that event is the same release, so the calendar's time and impact stand. Rows from official dates leave the forecast and previous blank.
- **Dates:** FRED's release calendar for the US events (`fred/release/dates` with `include_release_dates_with_no_data`), the ONS release calendar for the UK ones (`release-type=type-upcoming`), and the seeded FOMC (decisions and minutes), BoE and ISM dates. The first real run on 24 Dec 2026 showed that FRED had no 2027 dates yet, so `seeds/us_release_dates.csv` holds the official 2027 dates of the US data events and is used past the last date FRED has. Where FRED has a date, FRED wins. All free, with the keys already in use. US times are the usual release time from the seeds; ONS gives its own.
- **Limits:** only the events in `event_definitions`, so the flash PMIs and speeches are missing. No forecasts. The impact is this project's own rating, not Forex Factory's. FRED lists all three estimates of each quarter's GDP, so those rows say "GDP" without naming the estimate. Dates can move; each update replaces them.
- **Storage:** `scheduled_releases` (event, time, source, fetched time; migration 79c8cd03eca5), the next 60 days, replaced per event by the "schedule" step of `fxlens update`. The step fails, and names the events, if any of them has no date in those 60 days: all of them come out about once a month, so that means a source has run dry. Kept apart from `event_occurrences` on purpose: alerts, backtests, reactions and paper trading read that table, and a planned date must not trigger any of them.
- **API:** `GET /api/events/upcoming?days=35&ccy=USD,GBP&impact=high` (`coming_events`). It took in the separate `/api/events/scheduled` on 29 Dec 2026. The alerts keep their own list (`upcoming_events`), without the official dates.

## 30. v2: backups of the hosted database

Started 25 Dec 2026 (Eddy's pick), before the online alerts go live. From then on the paper trading rules and results exist only on Supabase, whose free plan has no backups. The archived calendar snapshots, which the forecasts come from, cannot be downloaded again either.

- **What:** a `backup` job in `update.yml`, after each of the three daily updates and also when the update failed. `scripts/backup-hosted-db.sh` dumps the `public` schema, encrypts it with gpg (AES-256) and keeps it as a GitHub artifact for 90 days, the longest a public repo allows. At most about 12 hours are lost.
- **Proof that it works:** each run restores the finished, encrypted file into an empty PostgreSQL and compares the exact row count of every table with the hosted one. The counts and the dump come from the same database snapshot, so the alerts can write in the meantime. Any difference, or a database with no releases, fails the job and GitHub emails.
- **Privacy:** artifacts of a public repo can be downloaded by anyone signed in to GitHub, and the data includes OANDA prices. So the script refuses to run without a passphrase of at least 32 characters, which is in the `production` environment and in Eddy's password manager.
- **Restore:** `scripts/restore-backup.sh`, by default into a separate local database, with `--to-hosted` over the hosted one in a single transaction. The dump is made with PostgreSQL 17 tools, and lines that PostgreSQL 16 does not know are left out, so it also loads into the local database.
- **Not included:** the Supabase timers and Vault keys, which the snippets in `hosting/supabase/` make again.
- **Ruled out:** Supabase Pro (paid), a private storage bucket at Cloudflare (needs a card), and Supabase's own storage (lost together with the database).
- **Tested on 25 Dec 2026** with made-up data and the real PostgreSQL 16 and 17 images: writes during the dump, a wrong passphrase, a damaged file, an empty database and a restore over newer tables. Against Supabase it has run after every update since 25 Dec 2026, and on 26 Dec a backup was restored on the Mac.

## 31. v2: high-end redesign

Started 25 Dec 2026 (Eddy's ask: the site stays private, but it should look and feel very high-end). Eddy approved the look the same day. All six pages have it.

- **The next release leads the page:** a full-width midnight blue band with the event's name, the time left (seconds on the last day), the UK time, and the forecast and previous of every line out at that moment. If several tracked events share the time, the one with the biggest typical move gives the name. An event that is not tracked still gets its countdown, and beside it the past moves of the next release that has them, with its name and date (added 27 Dec 2026, when the FOMC minutes left the band without a chart). That release can also come from the official dates of section 29.
- **How the pair usually takes it:** one line per release for the last 12, from 10 minutes before to 60 after, in pips from the price just before. The newest is white. The shaded area is the median size of the move at each minute, ignoring direction, mirrored above and below zero, so at every minute half of the moves were smaller. Pointing at a line names the release and its move. It follows the pair and side switches, breaks where prices are missing, and has a table for screen readers. It describes the past and is not a forecast.
- **API:** `GET /api/events/{code}/paths?limit=12&pair=GBP_USD` (limit up to 24), computed from stored M1 candles on each request, one call instead of one per release. It uses the same price rule as the reaction metrics (`domain/paths.py`), so minutes 1, 5, 15 and 60 equal `pips_t1`, `pips_t5`, `pips_t15` and `pips_t60`. Releases whose hour has not finished, or with no price before them, are left out.
- **Event table:** a heading for each week (section 29), the day once per group with "Tomorrow" or "In 3 days", the time once per moment, and the typical move as a figure and a bar. Several calendar lines can belong to one release, so the typical move and the arrow that opens past releases appear on the first of them only. Clicking anywhere on a tracked event's row does the same as its arrow, and the title links to the event's history. The impact column shows only with "High + medium", since the list of high-impact events would repeat one word. The per-row countdown is gone, since the band has it. Below 860 px each event is a card.
- **Two typical figures:** the table and the Events page use the releases since 2025 (section 34), the band uses the last 12, so they can differ. Each says which it is.
- **Event Detail:** the band shows the release's move after 60 minutes, its actual, forecast and previous, and links to the releases before and after. The chart beside it draws this release in white among the last 12 and says how many of them it was bigger than, ignoring direction (only releases with a price at 60 minutes are counted). A release older than the last 24 is not in that chart, which then shows the typical move instead. The candle chart and the reaction table follow below.
- **Event History:** the band shows the typical move after 60 minutes over the chosen number of releases (8, 16 or 24), with the usual time and the typical range, and the chart's heading says how often the pair rose and fell. On a phone every table on the page fits the screen: the summary drops its count column and the others become cards. "Did the first move hold?" has a bar of the shares beside the counts. Actual and previous are rounded as the agency publishes them, as in the pop-out, and halves round away from zero everywhere (0.35 is 0.4).
- **Events:** the band ranks the pair's events by typical move, each with its typical range behind it, and the list below follows the same order (events with no moves yet come last). Below 860 px each event is a card instead of a table that scrolls sideways.
- **Backtest:** the controls and the rule in words sit on the left of the band and the answer beside them: the average trade after the spread, whether it could be luck, and a line that adds the trades up from oldest to newest. Pointing at the line names the trade. While a new choice loads, the last result stays, dimmed, instead of blanking the page. The result figures and the grid of section 26 are side by side below, then the trades, the newest 25 first with a button for the rest.
- **Paper trading:** the band adds up every trade of every rule, stopped rules included, in time order. Rules on the same event can hold the same move twice, so this total says how the rules did together and is not an account balance. Each rule shows its record beside its newest 5 trades, with a button for the rest.
- **Trades on a phone:** the trade lists of both pages (`TradeTable`) become short lines with the result on the right, so it is never off the screen.
- **Sections instead of boxes:** a rule and a heading separate the parts of a page (`Panel`), and the band is one component (`Band`).
- **Font:** Archivo, from the `@fontsource-variable/archivo` package (SIL Open Font License), served with the site, so nothing is loaded from another company. This replaces the "no font package" choice of section 16. The countdown and the big figures use its medium weight, slightly wide, with digits of equal width so nothing jumps as the clock ticks (Eddy's pick, 26 Dec 2026).
- **Palette:** neutral graphite with one blue, midnight for the band and a light tint of it for links. The first version of the band was a bright cobalt; Eddy chose midnight on 26 Dec 2026, because it competes less with the numbers. Selected options are light on dark instead of blue, and impact levels are coloured words and bars without a filled background, so red is left for what matters.
- **Headlines:** This Week lists the last 24 hours. When no headline there mentions either currency, as over Christmas 2026, it shows the last 3 days instead, with the day beside each time, and says so.
- **README pictures:** retaken on 26 and 29 Dec 2026 on made-up data, because the repo is public and OANDA's terms do not allow showing its prices to others. Never commit a picture with real prices, or a notebook with its output (the M1 notebook's was cleared on 27 Dec 2026).
- **Browser tab:** each page names its tab ("CPI history | FX Event Lens"). The icon is `frontend/public/icon.svg`, a price that jumps at a release; the two PNG files beside it are drawn from it, for Safari and for a phone's home screen.
- **Fixed on the way:** the Events page scrolled sideways on phones and tablets, because a hidden table label escaped its scrolling box.

## 32. v2: do surprises move the pair, and does the move carry on?

Started 27 Dec 2026 (Eddy's pick, after section 20 showed that free sources hold no past forecasts). He chose to pay for one month of Finance Calendar's Build plan (US$9.99). This is a study run by hand first. Whether the site shows any of it is decided once the result is known.

- **Question:** when a US figure beats or misses its forecast, does the pair move the way that suggests, and does the move carry on after the first minute? It cannot say what the surprise will be.
- **Past forecasts** (`fxlens ingest consensus`, `sources/financecalendar.py`): `GET /history/consensus` for the five US events with an actual from FRED (`us-nfp`, `us-cpi-mom`, `us-core-pce-mom`, `us-gdp-qoq-annualised` advance only, `us-retail-sales`). It only fills `forecast` on releases already stored at the same time. A forecast from the Forex Factory snapshots is kept. A release at another time than stored is left empty and listed. An unexpected unit stops the command before anything is stored. Our own actuals stay, and theirs are compared as a check.
- **First real run, 28 Dec 2026** (releases since 2025): its results matched ours in 91 of 96 cases. In the other five ours was 0.1 higher, which fits the rounding in section 5; the 2024 retail sales figure proves it. Both forecasts we already had from Forex Factory were the same. It listed three releases at another time than stored, and BEA's pages showed that we were wrong. Its forecasts for June to December 2026 were then compared with Forex Factory's sister site: CPI was the same all seven times, and payrolls were within 5K and never on the other side of the result. Older forecasts were not compared. Finance Calendar says older forecasts may not be proven to date from before the release.
- **The study** (`fxlens study surprises`, `domain/surprise_study.py`): the surprise is the published figure minus the forecast. For all five events a higher figure should help the dollar, so the trade buys the dollar 1 minute after a figure above forecast and sells it after one below, closes after 15 or 60 minutes, and pays the spread. It is shown for every surprise, the larger half, and the older and newer halves of the releases. These groups were chosen before any result was seen, so that the best looking of many tries is not mistaken for an edge.
- **Result, 28 Dec 2026 (GBP/USD, about 10 years, 508 releases): no edge.** GBP/USD went the expected way in the first minute after 285 of the 380 surprises that moved it (75%), most clearly for CPI (61 of 71). Entering after that minute did not pay reliably for any event at either exit: the best average was +2.8 pips a trade with a t-score of 0.65. CPI made 8.1 pips a trade in the newer half of the releases and lost 4.1 in the older half. Retail sales lost steadily (4.6 pips over 15 minutes, t -3.48), but the opposite trade pays the spread as well and was not part of the question. It may be paper traded, not claimed.
- **Limits of that result:** six core PCE releases that came out at 10:00 were left out. For CPI and core PCE the larger half of the surprises is every surprise, because most are exactly 0.1. The link between surprise and move for payrolls and retail sales says little, since the figures of 2020 were many times larger than any other.
- **Kept apart:** `scripts/study-surprises.sh` collects the releases since 2017 in its own file, `data/surprise-study.db`. Ten years in the app's database would change every typical move on the site.
- **Private:** the data may be stored and used privately. The key stays in `.env`, and the answers stay under `data/`, which git ignores.

## 33. v2: past figures on the site

Started 28 Dec 2026 (Eddy's ask: use the paid month of Finance Calendar for the site as well, ISM included).

- **What:** past forecasts of the US data events, PPI, JOLTS and ADP included, and for the surveys (the two ISM reports, Michigan and the Conference Board) the forecast, the result and the previous figure. They appear where the site already shows figures: Event History, Event Detail and past releases. The graphs come from prices alone and do not need them. The FOMC minutes have no figure.
- **How:** `scripts/add-past-figures.sh`, by hand on the Mac. It runs `fxlens ingest consensus` on the local database, prints the checks of section 32, and does the same for the hosted database only after a typed yes. Only empty figures are filled in. `--forecasts-only` skips FRED and the ONS, and `--claims-only` reads only the weekly jobless claims.
- **Surveys:** a result is stored only while ours is empty, with the unit `index`, shown to one decimal. The previous figure is the result of the release before it in the same answer (for Michigan the final reading), and stays empty after a gap. It can be a revised figure.
- **Private use, Eddy's decision (28 Dec 2026):** ISM's terms do not clearly allow storing its figures, and Finance Calendar's plan does not include ISM's permission. He chose to keep them for himself: in the private databases and behind the sign-in, never in this repo or a public picture. Michigan's and the Conference Board's figures are treated the same way.
- **After the paid month:** new survey releases get a forecast from Forex Factory but no result. How to fill those is open.
- **First real run, 28 Dec 2026:** 24 forecasts for each ISM report, with 24 results for manufacturing and 22 for services. The two missing results are not in its answer. The script reads the FRED history again first, so that the corrections of section 5 reach the old releases. A run later that day, back to 2017, filled 96 more forecasts for each ISM report, with 96 and 95 results. Michigan and the Conference Board are still to be filled.

## 34. v2: back to 2017

Started 28 Dec 2026 (Eddy's ask: use the 10 years of data on the site, since it is paid for).

- **What:** every event has "Since 2017" (or the year it starts) beside Last 8, 16 and 24 on Event History, when more than 24 of its releases are stored. The summary, "Did the first move hold?" and the release list then cover every release, and each one opens its own chart. The picture at the top and the spread keep to the latest 24, because 120 lines cannot be read. The small charts come 24 at a time.
- **How far back:** payrolls, CPI, core PCE, GDP, retail sales, PPI and JOLTS from January 2017. ADP from October 2022, because it changed its method that August and FRED's series starts there. Weekly jobless claims (added later the same day) from January 2017, without the shared weeks (section 5). The FOMC decisions and minutes too, from the dates below. The BoE, ISM and UK events too (below).
- **FOMC since 2017** (added 28 Dec 2026, Eddy's ask): 63 decisions and 64 sets of minutes from before 2025, all out at 14:00 New York according to the Fed's own press releases. The two emergency rate cuts of March 2020 are left out, as they had no scheduled time and the second came on a Sunday evening as the market reopened for the week. They have no forecast here, so no surprise study. `fxlens seed` adds the dates, which a deploy runs by itself.
- **BoE, ISM and the UK figures since 2017** (added 28 Dec 2026, Eddy's ask that every event goes back equally far): 64 Bank Rate decisions, each date from the Bank's own summary of that meeting. Those of 7 May, 6 August and 5 November 2020 came out at 07:00. The two emergency cuts of March 2020 are left out like the Fed's. 96 reports of each ISM survey, from the press releases on PR Newswire. Six of those (February, March and December 2017) are stamped 09:00 there, but their own text says 10:00 and news sites reported them just after 10:00, so they are stored at 10:00. Services of 5 April 2017 is missing there and was confirmed elsewhere. UK CPI, the labour market and retail sales since January 2017 and monthly GDP since its first release in July 2018 come from the ONS (section 21), with a figure for every one of them.
- **Michigan and the Conference Board since 2017** (added 28 Dec 2026): 120 past releases of each, dates in section 5.
- **Older UK figures are today's version:** GDP and retail sales were revised since, sometimes a lot. April 2020 GDP is stored as -19.3%, and the first estimate said -20.4%. They have no past forecasts either, so nothing on the site compares them with one.
- **The usual figures stay recent** (`fxlens/recent.py`, 1 Jan 2025): the typical moves on Events and This Week, the alerts and their summaries, and the backtests ignore older releases, so nothing they say changes. Quiet years and the swings of 2020 say little about the next release. "Last 24" still means the last 24, which for GDP goes back to 2020.
- **The study on the page:** "Since 2017" also shows section 32 for its five events, worked out from the stored releases by `GET /api/events/{code}/surprises`. It says how often the pair went the expected way and what a trade a minute later made after the spread, with "could be luck" beside any average whose t-score is under 2. It can differ slightly from the result in section 32, which left out six core PCE releases.
- **Filling it in:** `scripts/add-past-figures.sh` reads the years from FRED, the ONS and Finance Calendar, first locally, then online after a typed yes. The next update fetches the prices.
- **Updates stay quick:** a release older than a week whose reaction is stored is settled, and `fxlens update` no longer checks its prices or recomputes it. If a price window fails, its reaction waits for the next run, so that a few candles from another release of that day cannot settle it. After a change to the reaction rules, run `fxlens compute reactions` for every event.
- **Six more core PCE releases at 10:00** (2018 to 2024), found by the study, are in `seeds/release_time_exceptions.csv`, each confirmed on BEA's own release.
- **Not yet:** backtests over the older releases.

## 35. v2: what to expect

Started 28 Dec 2026 (Eddy's ask: a panel that says what to expect from the next release, backed by analysis, so that he can see how far to trust the charts).

- **What:** a panel on each event's page (Event History), first under the band. This Week links to it from its band. It was on This Week until 29 Dec 2026, when Eddy asked for that page to be mainly about the events that are coming. It answers up to five questions from every stored release of that event, and says beside each pattern whether it holds up. It follows the pair switch. Directions are in the event's own currency, so they read the same from either side of the pair.
- **How far does it move?** The typical move after 60 minutes, the size that 8 in 10 stayed within, and both in dollars on an amount of the pair's first currency. The amount is typed on the panel and kept in the browser only (added 29 Dec 2026; it was always 1,000 before). The releases since 2025 lead, as everywhere else on the site, with every year beside them. This is a size and not a pattern, so it has no verdict.
- **Is it the release?** How often the half hour after the release moved more than the half hour before it.
- **Which way at first, and does that last?** For the twelve US events with past forecasts: how often the dollar went the way the surprise pointed after 1 minute and after 60. A figure exactly as forecast points nowhere and is left out of these two.
- **Bigger surprise, bigger move?** The typical move after the larger half of the surprises against the rest, and whether the two sizes go together (rank correlation, so that the figures of 2020 count once each).
- **Which way?** For an event without past forecasts, only how often its currency was higher after 60 minutes.
- **The rule for "Holds up"** (`domain/expect.py`): at least 30 releases, a pattern that luck alone would give less than 1 time in 100, and the same side in the older and the newer half of the releases. Fewer than 30 is "Too few releases" and anything else is "Could be luck". The questions, times and limits were fixed on 28 Dec 2026 before any result was seen.
- **Limits:** about 60 patterns are tested for each pair, so even at 1 in 100 a stray "Holds up" is possible. Traders often wait before a release, which makes the half hour before it quieter than usual and the comparison easier to pass. Events out at the same moment show the same move, so the panel says how many of an event's releases shared their minute with another tracked event, and Event Detail names it. The surveys have no results after the paid month (section 33), so their surprises stop there.
- **Not a signal:** the panel says so. Section 32 found that a trade entered after the first minute did not pay reliably, and a pattern in the first minute cannot be traded at the price before it.
- **API and CLI:** `GET /api/events/{code}/expect?pair=GBP_USD`, worked out from stored data on each request. `fxlens study expect` prints the same for every event side by side, with the chance of luck.
- **First real results, 28 Dec 2026** (GBP/USD, 17 events, releases since 2017):
  - **First minute:** the dollar going the surprise's way holds up for eight of the ten events, after 69% to 96% of their figures: ADP (47 of 49), CPI (61 of 71), payrolls (93 of 119), PPI (76 of 99), ISM manufacturing (91 of 120), core PCE (33 of 44), ISM services (83 of 116) and retail sales (76 of 110). GDP and JOLTS do not.
  - **An hour later:** it holds up for CPI (52 of 71), payrolls (76 of 119) and ISM services (74 of 116) only. This counts from the price before the release, so it includes the first minute. Section 32 is the test of entering after it.
  - **Bigger surprise, bigger move:** does not hold up for any event.
  - **Direction without a forecast:** does not hold up for any event.
  - **Is it the release:** holds up for all but GDP, JOLTS and ISM manufacturing.
  - **The three events added that evening:** consumer confidence holds up in the first minute (74 of 116) and not after an hour (53 of 116). Part of that can be JOLTS, which shared its minute about a dozen times since 2022. Michigan sentiment (62 of 115 in the first minute) and jobless claims have no pattern that holds up. After neither is the half hour reliably busier than the one before (66 of 120 and 203 of 364).
- **Beat, missed or in line** (added 28 Dec 2026, after Eddy asked whether past releases say how the figure came in): a word beside each past release that has a forecast, on Event History (list and small charts), Event Detail and the past releases pop-out, so the panel's counts can be checked by eye against the charts. "Beat" means higher than forecast, also for inflation. The UK unemployment rate and jobless claims say "Above" or "Below" instead, because there a higher figure is a weaker economy. The word has no green or red, because a higher figure is not good news for both sides of a pair. The tone of headlines (section 14) is not used in the panel: headlines are only stored since mid-December 2026.
- **Tried and removed** (29 Dec 2026, Eddy's pick): a "Converting today?" panel that said until when no release was due. It repeated the calendar and this panel, and waiting for a release to pass avoids a jump but does not give a better price on average. Only its amount box was kept.

## 36. v2: pounds into USDC around a release, and back at +0.5%

Started 29 Dec 2026 (Eddy's ask: would it help to know when to buy in?). This is how he used to trade: change pounds into USDC shortly before or after a release, and change back once that makes about 0.5% more pounds. It gains when GBP/USD falls. A study run by hand first. Whether the site shows any of it is decided once the result is known.

- **Question:** does it make money after costs, and more than the same trade on an ordinary day? Prices reach a target of 0.5% often by chance alone, so a high win rate proves nothing. The loss sits in the few trades that do not get there.
- **The trade** (`domain/round_trip.py`): 1,000 pounds, bought 30 minutes before or 5 minutes after a release, changed back when the ask reaches +0.5% after costs. If it never does, it is changed back anyway after 1 day, 1 week or 4 weeks, or kept with no limit. Each way costs the OANDA spread and 0.001% (his Coinbase fee).
- **Events:** every tracked release since 2017, with CPI, payrolls, the FOMC, the Bank of England and UK CPI as "the big five".
- **Ordinary days:** each trade is compared with the same clock time on the weekdays up to 14 days either side that have no tracked release within 3 hours.
- **When to buy:** the big five trades are split by the first five minutes (pound up 0.1% or more, down 0.1% or more, neither) and by the pound being above or below its average of the last 20 weekdays.
- **The rule for "holds up":** at least 30 trades, money made in both the older and the newer half, a chance of luck under 1%, and more than on ordinary days with a chance of luck under 1% as well. The chance comes from redrawing whole quarters, since trades close together share one move of the pound. "No limit" is not judged. The best version on 2017 to 2022 is also checked on 2023 onwards.
- **Fixed first:** all of the above was set on 29 Dec 2026 before any result was seen. Do not add versions until one looks good.
- **Checked on made-up prices:** in 120 made-up histories without any pattern, 1 of 720 answers wrongly said "holds up", and a planted fall after the big five was found. "No limit" ended at the target 99% of the time in those histories too.
- **How:** `fxlens ingest round-trip` collects the dates and every 5 minute candle since December 2016 in `data/round-trip/`, away from the app's database. `fxlens study round-trip` prints the answer and saves it there.
- **Limits:** OANDA's GBP/USD stands in for USDC-GBP on Coinbase, and the two have not been compared. Coinbase trades at weekends and OANDA does not. A limit order is taken as filled when the price touches it.
- **Result, 29 Dec 2026 (2,356 releases, prices to that day): no edge.** None of the versions held up.
  - **Big five, 30 minutes before, one week at most:** +0.5% was reached after 64% of 517 trades, and on 64% of ordinary days. The average trade lost 0.10 pounds on 1,000. A win makes 5, a typical miss lost 7.44 and the worst 48.23. Buying 5 minutes after came to +0.02.
  - **Within a day** the target was reached more often than usual (38% against 24%), because releases move the price more. They do so both ways, and the average trade lost 0.25.
  - **No limit:** 99% got there, but the longest wait was 1,510 days and 6 of 517 were still waiting. One pot of 1,000 pounds managed 25 trades in ten years and ended at 1,005 (986 when bought after).
  - **When to buy:** neither the first five minutes nor the 20 day average made a difference that could not be luck.
  - **Pick, then check:** the best of 132 versions on 2017 to 2022 (FOMC, bought after, 4 weeks) made 2.14 a trade then and lost 0.16 a trade from 2023.
  - **Costs:** at 0.05% each way the big five lost 1.06 a trade before and 0.77 after.

## 37. v2: do slow indicators say where GBP/USD goes next?

Started 29 Dec 2026 (Eddy's ask: can we predict whether the pound or the dollar will fall, and test it for a small edge?). Sections 32 and 36 looked at the minutes and days around releases. This looks 1, 4 and 13 weeks ahead. A study run by hand. A gauge goes on the site only if an indicator holds up. One did, see the end of this section.

- **Every Wednesday** each indicator says dollars or pounds, using only what was already published. The answer is compared with what the dollar then did, in pounds, at the Bank of England's 4pm rate.
- **The indicators** (`domain/indicators.py`), each with the direction research expects:
  - **Rate gap:** the US 5 year government yield is above the UK one. Also: the gap moved towards the US in 13 weeks.
  - **Economy:** US inflation and jobs call for higher interest rates than the UK's do. The Taylor rule: 1.5 x inflation, minus how far unemployment is above its 5 year average.
  - **Trend:** the dollar rose over 52 weeks. Also: over 13 weeks.
  - **Funds:** speculators in pound futures (CFTC, non-commercial) hold fewer pounds than their 3 year average. Also: they sold pounds over 4 weeks.
  - **Votes:** the majority of rate gap, economy, 52 week trend and funds.
- **Years:** 1993 (after the pound left the ERM) to 2016 to choose, 2017 onwards held back.
- **The rule for "holds up", all four:** in the older years a chance of luck under 5% and a pot that grows after costs. In the held-back years the same again. Its forecasts there, learnt from the older years, miss by less than guessing "no change".
- **Chance of luck:** the indicator is slid along the years, so that it keeps its long runs but no longer lines up with the prices. The chance is how often that does as well.
- **The pot:** in dollars when the indicator says so and in pounds otherwise, paying 0.05% each way. Interest is left out, as he holds USDC and pounds on Coinbase.
- **Fixed first:** all of the above was set on 29 Dec 2026 before any result was seen. Do not add versions until one looks good.
- **Checked on made-up prices:** in 200 made-up histories without any pattern, 7 of 4,800 answers wrongly said "holds up", in 4 of the histories. A planted rate gap effect of 10% a year was found in 32 of 60, 6% in 17 of 60 and 3% in 2 of 60. So a small real edge would usually be missed, and "did not hold up" does not prove there is none.
- **How:** `fxlens ingest indicators` fetches the public figures to `data/indicators/`, away from the app's database and with no keys. `fxlens study indicators` prints the answer and saves it there.
- **Limits:** inflation and unemployment are today's figures, not the first published ones. Unemployment has been revised a little, UK inflation has not. UK inflation before 1997 was worked out afterwards by the ONS. Reports held up by US government shutdowns count only from when they were out.
- **Result, 29 Dec 2026 (prices to 24 Dec): one of the eight held up, "economy".** It did so 4 and 13 weeks ahead. The other seven did not get through the older years at any distance.

  | Economy | Right, older | Right, held back | Edge, older | Edge, held back | Luck, older | Luck, held back | Pot a year, older | Pot a year, held back |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | 4 weeks ahead | 54% | 55% | 0.54% | 0.75% | 2.5% | 3.0% | 2.17% | 2.05% |
  | 13 weeks ahead | 57% | 60% | 2.11% | 2.01% | 0.3% | 3.5% | 2.27% | 1.56% |

  Edge is the dollar's gain after "dollars" minus its gain after "pounds". Always holding dollars made 0.93% a year in the older years and lost 0.36% a year since 2017.
- **Attempts to break it,** made after the result. They could only weaken it, not add a winner:
  - A separate calculation in pandas gave the same edges and the same view in every week.
  - With UK unemployment as first published (the ONS keeps every version since 2015), 4 weeks changed and luck in the held-back years was 4.1% and 3.9%. With made-up revisions of 0.1 to US unemployment on top, it stayed under 5% in 20 of 20 runs.
  - The same rule on five other currencies against the dollar (euro, Canadian dollar, yen, Swedish and Norwegian krone) had an edge above zero in the held-back years for all five at both distances. None was clear on its own (luck 10% to 47%), and they share the US figures.
  - Without 2022 the held-back edge 13 weeks ahead drops from 2.01% to 0.92%. No other single year matters as much.
  - It fades with age: with figures two months later, luck in the held-back years is 7% and 11%.
  - Inflation or jobs alone did not hold up. It takes both.
- **How to read it:** a lean, not a signal. It changes its mind once or twice a year, so ten years hold few separate calls. Its worst was "dollars" from May 2024 to June 2025, when the dollar lost 8.1%. The pot leaves out interest: pounds in a savings account could earn more than it made.
- The scripts of these checks are with the project files, in `fx-event-lens/indicator-study/`.

### The Outlook page

Added 29 Dec 2026 (Eddy chose a gauge with a live record). It has its own page, `/outlook`, so This Week stays about events.

- **The call:** `fxlens ingest outlook`, also a step of `fxlens update`, works out the "economy" rule above once a week, from Wednesday on, and stores it with the figures behind it (`outlook_calls`). It must stay the rule that was tested, and a test compares the two.
- **Never rewritten:** a stored call is not changed when figures are revised, and a missed week stays missing. A call made up afterwards would prove nothing.
- **Judged after 4 and 13 weeks** at the Bank of England's 4pm rate. The price at the call is the first 4pm rate that was still unknown when it was made. The rates are filled in as they come out, usually a day later.
- **The page** shows the call and why, the hit rates of the study beside the live score, every stored call, and each change of mind since 2017 with what the dollar did until the next one. The study's figures are fixed in `domain/outlook.py`.
- **The two scores must not be mixed:** the study's calls were worked out afterwards, the live ones were not.
- **One record for each database:** the website, the PC and the Mac each store their own. The website's is the one to read, because its updates run every day. `scripts/copy-db-to-hosted.sh` would replace it.
- **US inflation for October 2025 was never published** (government shutdown), so there is no yearly change for October 2026 either. The calls then use September's figures until November's count.
- **Not verified yet:** whether the Bank of England and FRED's download page answer GitHub's servers. If not, the update says "outlook FAILED" and the other steps still run.

## 38. v2: price alerts

Started 29 Dec 2026 (Eddy's ask). A Telegram message when a price gets where you want it, so nobody has to watch the chart. It saves time. It does not predict anything, and the study in section 36 found no edge in waiting for +0.5%.

- **Two kinds.** A **price** to reach, from below or above: one message, then done. A **fast move** of at least a chosen percentage (0.1 to 20) within 15 minutes, 1 hour or 4 hours, up, down or either way: it stays on until deleted.
- **Two markets.** USDC-GBP on Coinbase, the pair Eddy trades, and GBP/USD from OANDA. Coinbase's price can jump on its own when a large order empties the book, which OANDA's never shows. USDC-GBP is pounds per USDC, so it goes the other way to GBP/USD.
- **Jumps shorter than the check are seen.** Each pass reads one-minute candles since the alert was saved, at most 290 minutes back, and looks at the high and low of every minute. A pass every 5 minutes therefore misses nothing in between. The message still comes afterwards: up to about 5 minutes online, about 1 minute from a computer. A spike that lasts seconds is over by then, so these alerts tell you it happened and cannot be used to trade it. A resting limit order on Coinbase can.
- **How a move is measured** (`domain/price_alerts.py`): a rise is the high of a minute against the lowest price of the window before it, or that minute's own open; a fall is the mirror image. Within one minute it is unknown whether the high or the low came first, so those two are never compared.
- **No repeats.** Prices from before the alert was saved never count. After a move alert's message, only prices after that message count, so one jump sends one message. A failed send records nothing, and the next pass tries again.
- **Source:** Coinbase Exchange's public candles (`sources/coinbase.py`), free and without a key: 300 candles a request and 10 requests a second at most (documentation read 29 Dec 2026). A minute without a trade has no candle. GBP/USD uses the OANDA token the alerts already have. Nothing is fetched when no alert is waiting, and nothing fetched is stored.
- **Where:** the Price alerts page (`/alerts`), at most 20 waiting. `fxlens alerts check` and `watch` and the online timer (section 28) run the pass after the release messages. If one market cannot be reached, the other is still checked.
- **Silent mode** skips price alerts, because a price alert that went off silently would be used up without a message. They start when the online alerts go live.
- **One home:** the website and each computer keep their own alerts, like paper trading rules. Save them where the messages come from.
- **Checked on 29 Dec 2026** with real Coinbase prices: 279 of the last 290 minutes had a trade, and a price and a move alert went off at the right minutes. On 31 Dec 2026 a USDC-GBP alert saved on the website reached the phone, so Coinbase answers Vercel's servers.
- **Not verified yet:** a GBP/USD alert on real OANDA prices.

## 39. v2: pretend trades on Coinbase's price spikes

Started 30 Dec 2026 (Eddy's yes to a live test with pretend money). Eddy used to earn from moments when a large order ran through the USDC-GBP book on Coinbase: his order about 0.5% away was hit, and he sold back at the normal price. OANDA's prices never show this, so section 36 could not test it.

- **The study, 29 Dec 2026:** every USDC-GBP trade on Coinbase since the pair opened on 20 Apr 2021 (7.7 million, public). The rules were written down before any price was seen. The spikes are real and buying them made money on past prices, but they have become rare: 162 of 0.5% or more in 2024, 32 in 2025 and 17 in 2026. Since 2024 the price has typically stayed at the order for less than a second, so only an order that is already waiting catches one.
- **The rule** (`domain/spikes.py`), the same as in the study:
  - 1,000 pounds waits in an order to buy USDC 0.5% below the normal price, rounded down to 4 decimals, the steps Coinbase accepts. The normal price is the median close of the last 30 minutes that had a trade, worked out on the hour, so the order moves once an hour.
  - It counts as filled only when the price goes 0.05% past the order, because a price that just touches it does not show who was first in the queue.
  - The USDC is sold at the normal price of that moment, in a later minute, once the price goes 0.0001 past it. After 24 hours it is sold at the last price instead.
  - One trade at a time, always 1,000 pounds, and a fee of 0.001% each way.
- **This rule on past trades:** 85 trades and +345.60 pounds in 2021 (from April), 135 and +336.59 in 2022, 98 and +122.21 in 2023, 173 and +787.03 in 2024, 34 and +126.14 in 2025, 28 and +106.82 in 2026 (to 29 Dec). The worst trade lost 104.99 on 10 Mar 2023, when USDC was worth less than a dollar.
- **The record starts on 30 Dec 2026, 00:00 UTC,** the day after the study, so every trade in it is new. Do not tune the rule: a changed rule needs a new record. At two or three trades a month it takes many months to mean anything.
- **Nothing has to be watching.** Coinbase keeps its one-minute candles, so a pass (`spikes.py`) reads the minutes since the last one, up to 2 minutes ago, and works out what the order would have done. A computer that was off catches up, a day at each pass, and cutting the time into passes differently does not change the trades (tested). The website and each computer work out the same record by themselves.
- **When:** `fxlens alerts check` and `watch` and the online timer run the pass last. `fxlens update` runs a quiet one that stays 6 hours behind, so a computer without alerts has the record too and no message is lost.
- **Telegram:** one message when a trade is closed, with its result and the record so far, and one before it if the trade is still open at that pass. News older than 6 hours is stored without a message. A failed send stores nothing, so the next pass tries again. In silent mode (section 28) trades are recorded and nothing is sent.
- **Page:** a "Coinbase price spikes" section on the Paper trading page, under the rules: the total, trades that made money, best and worst, the order waiting now and every trade. In pounds, so it is not added to the pips at the top of the page.
- **Candles against trades** (checked 30 Dec 2026): the newest two hours of candles, and samples from 13 to 24 December, had the same high and low as the single trades in every minute. Samples from November and earlier differed in many minutes. So passes should run within days, and past years must be tested on trades.
- **Limits:** it assumes the whole order is filled. In 2026 every spike had more than 1,000 pounds traded past the order, but a larger order could be filled only in part. Tax, and interest the waiting pounds could earn elsewhere, are not counted. No order is ever placed and no Coinbase account is used.
- **Not verified yet:** whether Coinbase answers GitHub's servers, which the quiet pass in `fxlens update` needs, and a real spike trade message on the phone. Coinbase does answer the online alerts (section 38).

## 40. v2: Eddy's own Coinbase trades

Started 29 Dec 2026 (Eddy's ask). The studies so far use OANDA's prices and made-up rules. This page (`/trades`, "My trades") shows what his own trades from pounds to USDC and back really made. He also says that part of his profit came from sudden Coinbase price swings that the pound itself did not make, so the page separates the two.

- **Getting the trades in:** he picks his Coinbase CSV exports on the page. It reads the transaction history (with or without the ID column) and the old Coinbase Pro account and fills reports. Adding a file again, or one with overlapping dates, stores nothing twice.
- **Private:** the trades are never in the repo, a test, a picture or a log. For a transaction history the browser sends only the headings and the rows that mention USDC, so the name and the other coins stay on his computer. The database keeps the time, the amounts, the fee and the kind of each row. The encrypted backups (section 30) contain them too. The log of the hosted update is public, so its message has no counts. "Delete my trades" removes them from the database, while older backups run out after 90 days.
- **A round trip** (`domain/coinbase.py`): each sale of USDC for pounds, matched with the oldest USDC still held (first in, first out). Sales within 10 minutes of each other are one. The result is pounds received minus pounds paid, both after fees. USDC that came in another way has no known cost, so its sale is left out and the amount is shown. USDC sent away or swapped for another coin uses up the oldest purchases without a result. Moves between Coinbase and Coinbase Pro are ignored.
- **USDC not sold yet** is shown beside the total with what it is worth now. A trade that went wrong and is still being held would otherwise be missing from the record.
- **The pound or Coinbase:** `fxlens update` looks up OANDA's GBP/USD for each trade (the last minute that ended by then, at most 5 minutes old). What the same USDC would have made at those two rates is the pound's part. The rest is Coinbase's price against the market's, less fees. A sale counts as "better than the market" when the rest is 0.25% of the amount or more, a limit set before any of his trades were seen. No split at weekends, when OANDA has no prices. USDC is taken as one dollar, which was not true in March 2023.
- **Groups:** by Coinbase's price, by whether the first purchase was within an hour of a tracked release, and by year.
- **Not a tax calculation:** HMRC uses other matching rules.
- **Not checked yet:** the layout of Eddy's own export. The readers follow the column names and trade notes in BittyTax's open source Coinbase parsers and were tested on made-up files.
