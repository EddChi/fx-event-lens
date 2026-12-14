# FX Event Lens

A local tool for a discretionary GBP/USD trader. It shows the week's high-impact USD and GBP economic events and headlines, and charts how GBP/USD moved in the minutes around past releases of the same event.

It reads and analyses data only. It does not place trades or give signals.

The full plan is in [docs/SPEC.md](docs/SPEC.md).

## Status

M1 (prove the data): the notebook checks one US CPI release, and the results are in [docs/m1-findings.md](docs/m1-findings.md). Next: M2, the ingestion CLI.

## Setup

Requires Python 3.12 or newer and Docker.

1. Copy `.env.example` to `.env` in the repo root and fill in your API keys. `.env` is git-ignored.
2. Start the database and install the backend:

```bash
docker compose up -d --wait
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
alembic upgrade head
fxlens seed
pytest
```

`fxlens seed` loads the event catalogue and the FOMC and BoE decision dates from `seeds/`. Running it again changes nothing.

## Data sources

OANDA (prices), FRED (US release dates and actuals), Forex Factory weekly feed (forecasts), Finnhub (news). See section 4 of the spec for limits and caveats. No vendor data is committed to this repo.

## Licence

MIT
