# FX Event Lens

A local tool for a discretionary GBP/USD trader. It shows the week's high-impact USD and GBP economic events and headlines, and charts how GBP/USD moved in the minutes around past releases of the same event.

It reads and analyses data only. It does not place trades or give signals.

The full plan is in [docs/SPEC.md](docs/SPEC.md).

## Status

M0 (foundations). Next: M1, a notebook that checks the data against one US CPI release.

## Setup

Requires Python 3.12 or newer.

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Copy `.env.example` to `.env` in the repo root and fill in your API keys. `.env` is git-ignored.

## Data sources

OANDA (prices), FRED (US release dates and actuals), Forex Factory weekly feed (forecasts), Finnhub (news). See section 4 of the spec for limits and caveats. No vendor data is committed to this repo.

## Licence

MIT
