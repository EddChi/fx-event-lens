# 0006: Free, private hosting

Status: accepted, 22 Dec 2026. Adds a hosted copy to the local set-up in
[0005](0005-local-scheduled-update.md), which stays as it is.

## Context

The app only ran on the Mac and the PC. Eddy asked for continuous deployment from GitHub
with Cloudflare, chose Supabase for the database, and wants free options used before any
paid one. Two facts limit the choices:

- The API is Python with SQLAlchemy and does real work per request (backtests). A free
  Cloudflare Worker gets 10 ms of CPU per request, which is too little for it.
- OANDA's API agreement for Europe says not to disclose its rates to any other person, so
  the site cannot be public.

## Decision

- **Cloudflare Worker (free)** serves the built frontend and passes `/api` on. Cloudflare
  Access asks for a sign-in, and the Worker checks the signed token itself, so the site
  stays shut if Access is off or not set up.
- **Vercel Hobby (free)** runs the FastAPI app unchanged. Its address is public, so the API
  refuses any request without a key that only the Worker and the deploy job hold.
- **Supabase (free)** holds the PostgreSQL database, reached through its transaction pooler.
- **GitHub Actions (free for public repos)** checks, migrates and deploys on every merge to
  main, and runs `fxlens update` three times a day (started by Supabase since 24 Dec 2026,
  see [0007](0007-online-alerts-timer.md)).
- (Changed on 23 Dec 2026 by [0007](0007-online-alerts-timer.md).) The hosted copy is read only. The Mac stays the one place for paper trading rules and
  Telegram, so nothing is sent twice.

## Options not taken

| Option | Cost | Why not |
|---|---|---|
| Cloudflare Containers for the API | $5 a month | Works, and keeps everything on Cloudflare, but free options do the job. The first one to look at if Vercel stops fitting |
| Render free web service | Free | Sleeps after 15 minutes and takes about a minute to wake, which is most visits for one user |
| Google Cloud Run | Free allowance | Needs a billing account, so a mistake can cost money |
| Cloudflare Tunnel to the Mac | Free, plus a domain | Offline whenever the Mac sleeps |
| Rewriting the API for Workers or Supabase functions | Free | Two versions of the reaction and backtest maths to keep in step |

## Consequences

- Three more accounts and ten secrets to look after, all in one GitHub environment that only
  `main` can use.
- Free plans have no uptime promise. Supabase pauses idle projects and GitHub stops
  schedules after 60 days without repo activity.
- Update logs on a public repo are public. `fxlens update` prints counts, not prices.
- The API is plain FastAPI, so moving it later means changing one deploy step.
