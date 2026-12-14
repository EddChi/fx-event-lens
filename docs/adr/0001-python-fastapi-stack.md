# 0001: Python, FastAPI and React

Status: accepted, 13 Dec 2026

## Context

The core work is time-series handling: candles, time zones, joins between releases and
prices. The vendors (OANDA, FRED, Finnhub) all document Python first. The alternative was
Java 21 with Spring Boot, which I have already used in other projects.

## Decision

- Backend: Python 3.12, FastAPI for the read-only API, SQLAlchemy 2 and Alembic for the
  database, Typer for the command line.
- Frontend: React with Vite and TypeScript, charts with TradingView Lightweight Charts.

## Consequences

- pandas and the vendor examples can be used directly, and the M1 notebook code carried
  over into the package with little change.
- FastAPI generates the OpenAPI docs at `/docs` for free.
- Less Java practice, and FastAPI conventions had to be learned.
- Two languages in one repo, so CI has two jobs (backend and frontend).
