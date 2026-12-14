# 0005: Scheduled updates on the local PC

Status: accepted, 14 Dec 2026

## Context

The spec allowed either a GitHub Actions schedule or a local one. The database runs in
Docker on the PC.

## Decision

- One command, `fxlens update`, runs every step in order: calendar, news, FRED history,
  missing price windows, reactions.
- Windows Task Scheduler runs it at 09:30, 16:00 and 21:30 UK time through
  `scripts/run-update.ps1`, which logs to `data/logs/`. Those times are just after the
  usual price windows of UK data (07:00), US data (13:30) and FOMC decisions (19:00).
- The scripts run under the normal PowerShell execution policy, with no bypass.

## Consequences

- A GitHub Actions job could not reach a database on the PC, so it was ruled out.
- Updates only happen while the PC is on and logged in. A missed run is caught up when
  the PC is next on, and the first run after a break backfills what it missed.
- A failing step does not stop the others, and a failed price window is retried on the
  next run.
