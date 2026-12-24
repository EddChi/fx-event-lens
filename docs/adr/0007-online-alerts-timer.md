# 0007: Online alerts on a Supabase timer

Status: accepted, 23 Dec 2026. Changes one point of [0006](0006-free-private-hosting.md):
the hosted copy is no longer read only.

## Context

Telegram alerts and paper trading ran only on the Mac, so messages were missed whenever it
slept. Moving them online needs something that starts a check on time, for free. An alert is
due 15 minutes before a release, so a timer that is often 10 minutes late is no use.

## Decision

- **Supabase Cron** calls the API on Vercel every 5 minutes, and the API does one alerts pass.
- **Every 5 minutes, not every minute.** Vercel Hobby includes 4 hours of CPU a month, and
  going over can pause the whole API. Starting the app took 0.8 seconds of CPU in a test, so
  8,640 calls a month are about 2 hours even if every call is a fresh start. Every minute
  could be 10 hours.
- **Silent mode first.** The timer records what it would have sent, for comparison with the
  Mac, before it is switched to live.
- **Paper trading rules are changed on the site,** because the alerts read them from the
  hosted database.
- **The same timer starts the data updates** (added 24 Dec 2026). The work still runs on
  GitHub, but GitHub's own schedule started it hours late.

## Options not taken

| Timer | Why not |
|---|---|
| GitHub Actions schedule | GitHub says runs can be delayed or dropped |
| Vercel Cron | Once a day on the free plan, at any time within the hour |
| Cloudflare Cron Triggers | Late, skipped and repeated runs for over 3 hours on 26 Oct 2026, and other reports that autumn |
| cron-job.org | Every minute and free, but one more account, and no promise of punctuality. The first one to try if Supabase disappoints |

## Consequences

- Supabase publishes no promise of punctuality either, which is why silent mode exists. In
  the first 20 hours all 236 checks ran, at most 0.6 seconds late, and the API used 35
  seconds of CPU.
- Paper trading results and summaries can arrive up to 5 minutes later than from the Mac.
- If Supabase pauses the project, the alerts and updates stop too. A separate GitHub
  workflow checks for that and fails, which sends an email.
- A GitHub token that can start this repository's workflows is in Supabase Vault. It
  expires, and the updates stop until it is replaced.
- The API key and the OANDA and Telegram keys are now in more places: Supabase Vault holds
  the first, Vercel the others.
