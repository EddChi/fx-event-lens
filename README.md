# FX Event Lens

A local tool for a discretionary GBP/USD trader, with EUR/USD as a second pair (switch at the top of every page). A second switch shows every move from the USD side instead, for someone holding dollars against pounds. It shows the week's high-impact USD and GBP economic events and headlines, and charts how GBP/USD moved in the minutes around past releases of the same event.

It reads and analyses data only. It does not place trades or give signals.

The full plan is in [docs/SPEC.md](docs/SPEC.md).

## Screenshots

Every price, figure and headline in these pictures is made up.

This Week: a countdown to the next release and how the pair usually takes it, then the high-impact events of the next five weeks, week by week in UK time, beside recent headlines. This week's come from Forex Factory with forecasts, the later ones from the official release calendars.

![This Week page](docs/images/this-week.png)

Event Detail: one release's move set against the last 12, GBP/USD candles around it and the reaction in pips. Above the candles, a short debrief (newer than this picture) says how the figure compared with its forecast, whether the move was bigger than usual, whether the first move held and what it meant for changing pounds into dollars. Debrief in the header opens the release that has just passed.

![Event Detail page](docs/images/event-detail.png)

Event History: the typical move, what past releases say to expect from the next one (with how far each pattern can be trusted) and summary stats. Further down the page: how often the first move held or reversed, how wide the bid/ask spread gets around the release and how fast it settles, and a small chart for each of the last eight releases.

![Event History page](docs/images/event-history.png)

The header also links to an Events page (every tracked event, how many releases are stored and how big the move usually is) the Backtest page (with a grid of every entry and exit time for the chosen rule) and Paper trading (rules saved from the Backtest page, tracked on new releases with each result sent to Telegram). Event Detail has links to the previous and next release of the same event. A "Past releases" button on This Week and Events opens a chart of that event's past figures against forecast and the GBP/USD move after each.

## Status

M1 (prove the data): the notebook checks one US CPI release, and the results are in [docs/m1-findings.md](docs/m1-findings.md). M2 (ingestion CLI) is done. M3 (analysis and API) is done. M4 (frontend) is done: This Week, Event Detail and Event History pages. M5 (polish) is nearly done: scheduled updates, screenshots, decision records and a write-up of the results in [docs/what-i-found.md](docs/what-i-found.md). What is left is checking that a fresh clone runs by following this README.

## Setup

Requires Git, Python 3.12 or newer, Docker (Docker Desktop on Windows or macOS, and it must be running), and Node.js 22.12 or newer for the frontend.

On macOS, check these first. Each one came up on a real fresh install:

- Clone the repo outside iCloud-synced folders such as Documents and Desktop, for example into `~/fx-event-lens`. GitHub Desktop suggests `~/Documents/GitHub` by default, so change it. iCloud can mark files in the venv as hidden, and Python then skips them, which shows up as `ModuleNotFoundError: No module named 'fxlens'`.
- If your prompt starts with `(base)`, Conda is active. Run `conda deactivate` in each terminal first, or its Python and pytest get used instead of the project's.
- `docker --version` must work in a new terminal. If it says command not found while Docker Desktop is running, add `export PATH="/Applications/Docker.app/Contents/Resources/bin:$PATH"` to `~/.zprofile` and open a new terminal.
- Finder hides files that start with a dot. Press Cmd+Shift+. to see `.env`.

1. Copy `.env.example` to `.env` in the repo root (next to this README, not in `backend/`) and fill in your API keys. `.env` is git-ignored.
2. Start the database and install the backend:

```bash
docker compose up -d --wait
cd backend
python3.12 -m venv .venv         # Windows: python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
alembic upgrade head
fxlens seed
python -m pytest
```

`fxlens seed` loads the event catalogue and the central bank and survey dates from `seeds/`. Running it again changes nothing.

3. Load the data. A new database is empty, so the pages have nothing to show until this has run once:

```bash
fxlens update
```

The first run fetches release dates from FRED and GBP/USD and EUR/USD candles from OANDA for every release since 1 Jan 2025, about 245 price windows, so it takes around 3 minutes (most of it is FRED, which allows about 2 requests a second). You can start the app in step 4 while it runs and refresh the pages once it finishes. Later runs only fetch what is new. To keep it up to date on Windows, see "Keeping the data up to date" below. On macOS, see the same section for a launchd schedule. On Linux, run `fxlens update` by hand or from cron.

4. Run the app. The API and the frontend run in two terminals:

```bash
# terminal 1, in backend/
fxlens serve

# terminal 2, in frontend/
npm install
npm run dev
```

Then open http://localhost:5173. The frontend forwards `/api` requests to the API on port 8000. Frontend checks: `npm test`, `npm run lint`, `npm run build` and `npm run format:check`. The Cloudflare Worker in `hosting/` has `npm test`, `npm run typecheck`, `npm run format:check` and `npm run check`.

## Commands

All commands are safe to re-run: they upsert, so repeating one leaves the same rows. `ingest calendar` only stores a new snapshot when the feed has changed, and waits at least 5 minutes between fetches.

```bash
fxlens seed                                   # event catalogue, central bank and survey dates
fxlens ingest prices --event US_FOMC          # GBP/USD M1 candles around every past FOMC decision (--instrument EUR_USD for EUR/USD)
fxlens ingest prices --from 2026-12-10T13:00Z --to 2026-12-10T15:30Z
fxlens ingest history --event US_CPI --since 2025-01-01   # US release dates and first-print actuals from FRED
fxlens ingest ons --event UK_CPI              # UK release times and figures from the ONS (no key)
fxlens ingest calendar                        # snapshot this week's Forex Factory calendar
fxlens ingest news                            # latest Finnhub forex and general headlines
fxlens compute reactions --event US_CPI       # pip moves after each past release, from stored candles
fxlens compute forecasts                      # copy forecasts from stored calendar snapshots onto releases
fxlens ingest outlook                         # this week's lean towards dollars or pounds, stored once
fxlens update                                 # everything above that is due, in order
fxlens serve                                  # the API, docs at http://127.0.0.1:8000/docs
fxlens alerts check --dry-run                 # Telegram alerts due in the next 15 minutes (see below)
fxlens compute sentiment                      # tag headlines with FinBERT (optional install, see below)
fxlens backtest --event US_CPI --entry 1 --exit 60 --mode follow   # test a simple rule on past releases, after the real spread
fxlens paper add --event US_CPI --mode fade   # paper trade a rule on new releases (also a button on the Backtest page)
fxlens backtest --event US_CPI --mode buy_usd --entry -1   # always buy USD 1 min before each release
fxlens ingest consensus                       # past US forecasts and survey results (optional, paid key). See scripts/add-past-figures.sh
fxlens study expect                           # what past releases say to expect, and what could be luck
fxlens study surprises                        # do beats and misses move the pair? See scripts/study-surprises.sh
fxlens paper list                             # saved rules and their records (paper stop / paper delete <id>)
fxlens paper export                           # copy rules to data/paper-rules.json; `fxlens paper import` on the other computer
fxlens --help                                 # everything else
```

Raw API responses are saved under `data/raw/` (git-ignored).

## Hosting (optional)

A private copy can run online on free plans: Cloudflare for the site and sign-in, Vercel for the API, Supabase for the database. GitHub Actions deploys it after every merge to main once all checks pass, and updates its data three times a day. It can also send the Telegram alerts and run paper trading, so no computer has to stay awake. Nothing is deployed until you switch it on. Steps are in [docs/hosting.md](docs/hosting.md).

## Keeping the data up to date

`fxlens update` fetches the calendar, news, new FRED releases and the prices around any release that has none yet, then recomputes the reactions. To run it automatically on Windows, register a Task Scheduler task once (PowerShell):

```powershell
.\scripts\schedule-update.ps1   # from the repo root
```

It runs daily at 09:30, 16:00 and 21:30 while you are logged in. It starts Docker Desktop if it is not running and waits up to 5 minutes for the database. A run missed while the PC was off or asleep happens as soon as it is back on. Each run is logged in `data\logs\`. Remove the task with the same command plus `-Remove`, or pick other times with `-Times 08:00,18:00`.

On macOS, install a launchd job once (Terminal, from the repo root):

```bash
./scripts/schedule-update-mac.sh   # add --times 08:00,18:00 for other times, or --remove
```

It runs at the same times, opens Docker Desktop if needed and logs to `data/logs/`. If the Mac is asleep at a run time, the run happens when it wakes; if it is shut down, that run is skipped.

## Alerts on your phone (optional)

`fxlens alerts` sends a Telegram message about 15 minutes before each high-impact USD or GBP release, with the forecast, the previous value and how GBP/USD moved after past releases of the same event. About an hour after the release it sends a second message with how GBP/USD actually moved, whether the first move held, and how that compares with past releases (needs the OANDA token too). If you paper trade any rules (the Paper trading page), it also sends each rule's result about 2 minutes after its exit. Save those rules on the computer that runs the alerts. The Price alerts page adds messages for a price you choose, or a fast move, in USDC-GBP on Coinbase or GBP/USD. You also get a message for each pretend trade on Coinbase's price spikes (on the Paper trading page). The hosted copy can do all of this instead: see [Online alerts](docs/hosting.md#online-alerts-optional).

1. In Telegram, message @BotFather, send `/newbot` and follow the steps. Put the token it gives you into `.env` as `TELEGRAM_BOT_TOKEN`.
2. Send your new bot any message, then find your chat id and put it into `.env` as `TELEGRAM_CHAT_ID`:

```bash
fxlens alerts chat-id
```

3. Check it works, and see what would be sent right now:

```bash
fxlens alerts test
fxlens alerts check --dry-run
```

4. Keep it running. `fxlens alerts watch` checks every minute until you stop it. On Windows, this starts it at every log on and also starts it now (PowerShell):

```powershell
.\scripts\schedule-alerts.ps1   # from the repo root, add -Remove to stop and remove it
```

On macOS, this installs a launchd agent that starts it at every log in and also starts it now (Terminal, from the repo root):

```bash
./scripts/schedule-alerts-mac.sh   # add --remove to stop and remove it
```

It opens Docker Desktop if needed and keeps the Mac from idle sleeping while it runs. Closing the lid still puts the Mac to sleep.

Alerts only go out while the computer is on and awake. The log is in `data/logs/alerts-YYYY-MM.log`. Run alerts on one computer only: each has its own database, so running both sends every alert twice.

## Headline sentiment (optional)

The headlines on This Week can be tagged positive, negative or neutral by FinBERT, a model trained on financial text, together with whether each one is about the US, the UK or the eurozone. The tag describes the headline's tone. It is not a prediction for GBP/USD: good US news often pushes GBP/USD down.

It needs a larger install (PyTorch is a few hundred MB, and the model downloads about 440 MB on first use):

```bash
cd backend
pip install -e ".[sentiment]"
fxlens compute sentiment
```

After that, `fxlens update` tags new headlines on every run. Without the install, update reports the step as skipped.

## Data sources

OANDA (prices), FRED (US release dates and actuals), ONS (UK release times and actuals), Forex Factory weekly feed (forecasts), Finnhub (news). See section 4 of the spec for limits and caveats. No vendor data is committed to this repo.

## Design notes

The spec is [docs/SPEC.md](docs/SPEC.md). The main decisions and their trade-offs are in [docs/adr/](docs/adr/README.md), and the checks of computed numbers against outside sources are in [docs/verification.md](docs/verification.md). What the data shows so far is in [docs/what-i-found.md](docs/what-i-found.md).

## Licence

MIT
