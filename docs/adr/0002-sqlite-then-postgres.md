# 0002: SQLite for the notebook, PostgreSQL from M2

Status: accepted, 13 Dec 2026

## Context

M0 and M1 only needed to prove that the data was usable. From M2 the project stores
several tables that are written by many commands and read by the API.

## Decision

- No database server in M0 and M1. The notebook works in memory.
- From M2, PostgreSQL 16 in Docker Compose with Alembic migrations.
- The models only use portable column types, so the whole test suite also runs on a
  temporary SQLite file. CI runs it on both.

## Consequences

- `docker compose up -d --wait` is the only extra step to get a database.
- Tests are fast by default (SQLite) and still checked against the real database (CI).
- SQLite drops time zones, so the code adds UTC back when it reads times. This is handled
  in one helper per module.
- On a PC that already has PostgreSQL on port 5432, the container uses 5433.
