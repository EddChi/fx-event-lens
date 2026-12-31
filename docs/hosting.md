# Hosting the app online

A private copy of the app that works from any browser with the Mac and the PC switched off. It uses only free plans. The reasons for each choice are in [ADR 0006](adr/0006-free-private-hosting.md).

```
browser -> Cloudflare Access (sign-in) -> Cloudflare Worker -> API on Vercel -> Supabase
                                          (serves the pages)   (FastAPI)        (PostgreSQL)

GitHub Actions: checks, then migrates and deploys on every merge to main
GitHub Actions: `fxlens update`, started by Supabase Cron at 09:37, 16:37 and 21:37 UK time,
                then an encrypted backup of the database
Supabase Cron: calls the API every 5 minutes for Telegram alerts and paper trading (optional)
```

Keep it private. OANDA's API agreement for Europe says not to disclose its rates to any other person, so nobody else should be given a sign-in.

## What the hosted copy does not do

- It sends no Telegram messages until you set up the online alerts (below). Until then the Mac does, and only rules saved on the Mac are announced.

## Set-up (once)

The app stays exactly as it is until step 6. Keep the values you collect in a password manager, not in the repo. The database password, tokens and keys are all secrets.

Make the shared key first. The Worker sends it to the API, and the API refuses requests without it:

```bash
openssl rand -hex 32
```

### 1. Supabase (database)

1. Create a project at [supabase.com](https://supabase.com) on the Free plan, region London (`eu-west-2`). Untick the options that open the tables through the Data API: the app connects to PostgreSQL directly and does not use it.
2. Press **Connect** and copy the **Transaction pooler** address, the one with port `6543`. Put your database password in it. If the password has symbols such as `@` or `/`, reset it to letters and numbers, because symbols break the address.
3. On the Mac, add the address to `.env` in the repo root as `HOSTED_DATABASE_URL=...`.
4. Copy the local database over. The script shows both row counts and asks before it replaces anything:

```bash
cd ~/fx-event-lens
git switch main
git pull
docker compose up -d --wait
(cd backend && .venv/bin/alembic upgrade head)
./scripts/copy-db-to-hosted.sh
```

### 2. Vercel (API)

Create a free Hobby account at [vercel.com](https://vercel.com), then link the `backend` folder to a new project. Accept the defaults, name it for example `fx-event-lens-api`, and say no to connecting the Git repository, because GitHub Actions does the deploys:

```bash
cd ~/fx-event-lens/backend
npx vercel login
npx vercel link
npx vercel env add DATABASE_URL production      # paste the Supabase address
npx vercel env add FXLENS_API_KEY production    # paste the shared key
cat .vercel/project.json                        # shows orgId and projectId for step 4
```

Then create a token at [vercel.com/account/tokens](https://vercel.com/account/tokens) with its scope set to this one project.

### 3. Cloudflare (site)

1. Create a free account at [dash.cloudflare.com](https://dash.cloudflare.com). Open **Workers & Pages** once so that it gives you a `workers.dev` address.
2. Create an API token from the **Edit Cloudflare Workers** template, limited to your account.
3. Copy the account ID from the Workers & Pages page.

### 4. GitHub

In the repo, open **Settings, Environments** and create `production`. Under deployment branches allow only `main`. Add these to that environment:

| Secret | Value |
|---|---|
| `DATABASE_URL` | the Supabase address, port 6543 |
| `FXLENS_API_KEY` | the shared key |
| `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID` | from step 2 |
| `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | from step 3 |
| `OANDA_API_TOKEN`, `FRED_API_KEY`, `FINNHUB_API_KEY` | the same as in `.env` |
| `BACKUP_PASSPHRASE` | from [Backups](#backups) below |

| Variable | Value |
|---|---|
| `API_ORIGIN` | `https://<project>.vercel.app`, from the project's Domains page on Vercel, with no slash at the end |

### 5. First deploy

Under **Settings, Secrets and variables, Actions, Variables**, add a repository variable `HOSTING_ENABLED` with the value `true`. This is the on switch for both workflows. Then open **Actions, CI, Run workflow** and run it on `main`.

The deploy job prints the site's address, `https://fx-event-lens.<your-name>.workers.dev`. Opening it now shows "Sign-in is not set up yet", which is right: the Worker refuses everyone until step 6.

### 6. Switch the sign-in on

1. In Cloudflare open **Compute, Workers & Pages** and press **Set up Zero Trust**. Pick **Zero Trust Free** ($0, up to 50 users). It goes through a checkout page that may ask for a card.
2. Cloudflare gives you a random team name. To change it, use **Zero Trust, Settings, Team domain** now, because a later change breaks the sign-in until `ACCESS_TEAM_DOMAIN` is updated and deployed.
3. Open **Workers & Pages, fx-event-lens, Security** and press **Enable access**. Choose **All traffic** and add the **Cloudflare account members** policy. Do not use an email domain: `gmail.com` would let in everyone with a Gmail address.
4. Press **Manage in Zero Trust** on the same page, open the application's **Additional settings** tab and copy the **Application Audience (AUD) Tag** (64 letters and numbers, not the policy ID).
5. Add three more variables to the `production` environment on GitHub:

| Variable | Value |
|---|---|
| `ACCESS_TEAM_DOMAIN` | `https://<team>.cloudflareaccess.com`, with no slash at the end |
| `ACCESS_AUD` | the tag from point 4 |
| `SITE_URL` | the site's address, with no slash at the end |

6. Run the CI workflow on `main` once more, then open the site and sign in.

## Online alerts (optional)

Sends the Telegram alerts, summaries and paper trading results without the Mac. The timer starts in silent mode, so you can compare it with the Mac first. The reasons are in [ADR 0007](adr/0007-online-alerts-timer.md).

### 1. Give the API its keys

Do this before merging or deploying, because Vercel only reads new values on the next deploy. Use the values from the Mac's `.env`:

```bash
cd ~/fx-event-lens/backend
npx vercel link                                  # once per computer: pick the fx-event-lens-api project
npx vercel env add OANDA_API_TOKEN production
npx vercel env add TELEGRAM_BOT_TOKEN production
npx vercel env add TELEGRAM_CHAT_ID production
```

The message after a release ends with a link to its page. The deploy job gives the API the site's address from the GitHub variable `SITE_URL`, so there is nothing to set on Vercel.

### 2. Start the timer in silent mode

After the deploy, open the **SQL Editor** on Supabase, paste [`start-alerts.sql`](../hosting/supabase/start-alerts.sql), replace `PASTE-FXLENS_API_KEY-HERE` with the shared key and press **Run**. If your API has another address, change that line too. The editor can save what you type, so delete the snippet afterwards.

Ten minutes later, run [`check-alerts.sql`](../hosting/supabase/check-alerts.sql). Each row should have status 200 and `"mode":"silent"`.

### 3. Compare with the Mac

After a release or two, compare the times. On the Mac:

```bash
cd ~/fx-event-lens
docker compose exec db psql -U fxlens -d fxlens -c "select release_at_utc, sent_at, summary_sent_at from alerts_sent order by 1 desc limit 5"
```

In the SQL Editor on Supabase:

```sql
select release_at_utc, sent_at, summary_sent_at from alerts_sent order by 1 desc limit 5;
```

### 4. Go live

Pick a time with no release in the next hour or the last two. First stop the alerts on the Mac:

```bash
cd ~/fx-event-lens
./scripts/schedule-alerts-mac.sh --remove
```

Then run [`go-live.sql`](../hosting/supabase/go-live.sql) in the SQL Editor. Last, add a repository variable `ALERTS_ONLINE` with the value `true` on GitHub, next to `HOSTING_ENABLED`, so that the "Check the hosted timer" workflow emails you if the alerts stop.

From now on, save, stop and delete paper trading rules and price alerts on the website. Price alerts are not checked in silent mode, so this is also when they start. To undo it, run `select cron.unschedule('fxlens-alerts');` on Supabase, delete `ALERTS_ONLINE`, and run `./scripts/schedule-alerts-mac.sh` on the Mac.

To check that a real message arrives, save a price alert on the website's Alerts page for a price that is already reached, such as USDC-GBP "Falls to" a price above the current one. It goes off within about 7 minutes.

### Change the shared key

Do this if the key may have been seen by someone else. It takes about 15 minutes. The site and the timer fail for a few of them, so pick a time with no release close by.

1. Make a new key with `openssl rand -hex 32` and save it in your password manager.
2. On Vercel, open the project's **Environment Variables** and edit `FXLENS_API_KEY`.
3. On GitHub, open **Settings, Environments, production** and update the secret `FXLENS_API_KEY`.
4. Open the latest **CI** run on `main` and press **Re-run all jobs**. Its last step checks that Vercel and GitHub have the same key.
5. In the **SQL Editor** on Supabase, paste [`change-key.sql`](../hosting/supabase/change-key.sql), put the key in it and press **Run**. It refuses anything that is not a key. Then delete the snippet.
6. After the next multiple of 5 minutes, run `check-alerts.sql`. The newest row should have status 200.

## Data updates on time

Supabase starts the "Update hosted data" workflow, because GitHub's own schedule can be hours late. The update itself still runs on GitHub. Do step 2 of the online alerts first.

1. On GitHub, create a [fine-grained token](https://github.com/settings/personal-access-tokens/new). Under **Repository access** choose **Only select repositories** and pick `fx-event-lens`. Under **Permissions** add **Actions** with **Read and write**, and nothing else. Give it a year.
2. In the **SQL Editor** on Supabase, paste [`start-updates.sql`](../hosting/supabase/start-updates.sql), replace `PASTE-GITHUB-TOKEN-HERE` and press **Run**. If your repo has another name, change the address too. Delete the saved snippet afterwards, because it contains the token.

When the token is about to expire, make a new one and run the snippet again.

## Backups

Supabase's free plan has no backups. With the online alerts live, the paper trading rules and results exist only there, and the stored forecasts cannot be downloaded again. So every data update ends with a backup job. It dumps the database, encrypts the file, restores that file into an empty PostgreSQL and compares the row count of every table. GitHub keeps each file for 90 days and emails you if the job fails.

The repo is public, so anyone signed in to GitHub can download the files. The passphrase is what keeps them private, so it has to be long and random.

Set-up, once:

1. Make a passphrase in a terminal on the Mac:

   ```bash
   openssl rand -base64 32
   ```

2. Save it in your password manager. Without it no backup can be opened, and GitHub never shows a secret again.
3. On GitHub, open **Settings, Environments, production** and add it as the secret `BACKUP_PASSPHRASE`.

If you ever change the passphrase, keep the old one for 90 days, because older files still need it.

To look at a backup, open a run of **Actions, Update hosted data**, and download `hosted-database-backup` at the bottom of the page. Then, with Docker running:

```bash
cd ~/fx-event-lens
docker compose up -d --wait
unzip -o ~/Downloads/hosted-database-backup.zip -d ~/Downloads/fxlens-backup
./scripts/restore-backup.sh "$(ls -t ~/Downloads/fxlens-backup/fxlens-*.sql.gz.gpg | head -1)"
```

It asks for the passphrase and fills a separate local database, `fxlens_restored`. Your own local data is not touched.

To put a backup online again, add `--to-hosted` to the same command. It uses `HOSTED_DATABASE_URL` from `.env`, asks first, and replaces everything in the hosted database or changes nothing at all. For a new Supabase project, change that address first, then `DATABASE_URL` on Vercel and GitHub, and run the SQL snippets for the timers again, because timers and Vault keys are not in the backup.

## Day to day

- **Deploys:** merging a pull request deploys it once every check has passed. The last step, `scripts/check-hosted.sh`, fails the run if the API does not answer or if either address shows anything without a sign-in or key.
- **Undo a deploy:** revert the pull request on GitHub and merge the revert. Database migrations are not undone.
- **Data:** the "Update hosted data" workflow runs three times a day and takes about 7 minutes, mostly the many small queries from GitHub to London. New headlines get their positive, negative or neutral tag from a second job a few minutes later. GitHub emails you when a run fails. A second workflow, "Check the hosted timer", fails if there was no update in the last 14 hours. To run an update now, use **Actions, Update hosted data, Run workflow**.
- **Paper trading rules:** with the online alerts live, change them on the website, and do not run the copy script: it refuses, because it would replace the newest rules. Before that, change them on the Mac and run `./scripts/copy-db-to-hosted.sh` there. It replaces the hosted data with the Mac's, which has the same releases and prices. Pull `main` and run `alembic upgrade head` first, as in step 1, so that the tables match the deployed code.
- **Switch it off:** delete the `HOSTING_ENABLED` variable. That stops deploys and updates; delete the projects on Vercel, Cloudflare and Supabase to take it down.

## Free plan limits (checked 22 Dec 2026)

| Service | Limit | What it means here |
|---|---|---|
| Supabase | 500 MB database, 5 GB a month out, no backups | The copy script prints the local size. See [Backups](#backups). |
| Supabase | Paused after about a week with too little activity | A check every 5 minutes should keep it awake, though Supabase does not promise it. It emails first, and a paused project keeps its data. |
| Vercel Hobby | 4 hours of CPU a month, personal use only | Enough for one person. The online alerts use roughly 10 to 20 minutes of it (35 seconds in the first 20 hours). Going over pauses the API rather than charging. |
| Cloudflare Workers | 100,000 requests a day, 10 ms CPU each | The Worker only checks the sign-in and passes data on. |
| GitHub Actions | Schedules stop after 60 days with no activity in a public repo | Only the "Check the hosted timer" workflow has a schedule, so you would lose its warnings, not the updates. GitHub shows a button to turn it back on. |

## If something is wrong

| What you see | Likely cause |
|---|---|
| The step "The online alerts are running" fails | The timer stopped or every pass fails. `check-alerts.sql` shows why |
| `check-alerts.sql` shows status 401 | The key in Supabase is not the one on Vercel. Run `change-key.sql` with the right one |
| The step "The data was updated in the last 14 hours" fails | Usually the GitHub token expired: `check-alerts.sql` then shows a 401 from GitHub. Make a new one and run `start-updates.sql` again |
| The job "backup" fails with "BACKUP_PASSPHRASE is not set" | Add the secret as in [Backups](#backups) |
| The job "backup" fails with "server version mismatch" | Supabase moved to a newer PostgreSQL. Raise both `postgres:17` images in `update.yml` |
| It shows 503 and "... is not set" | That key is missing on Vercel. Add it and deploy again |
| It shows no rows | The timer is not running, or Supabase was paused. Run `start-alerts.sql` again |
| "Sign-in is not set up yet" | `ACCESS_TEAM_DOMAIN` or `ACCESS_AUD` is missing, or CI has not run since they were added |
| "The Cloudflare Access sign-in is not valid" on every load | One of those two has a typo or a slash at the end |
| "The API address or key is not set" | `API_ORIGIN` or `FXLENS_API_KEY` is missing on GitHub |
| "Missing or wrong key" | The key on Vercel and the one on GitHub differ |
| The API check fails with 401 or 302 although the keys match | Vercel's own Deployment Protection covers the production address. Under Settings, Deployment Protection, use Standard Protection |
| "The API answered 500" on every page | `DATABASE_URL` or `FXLENS_API_KEY` is missing on Vercel. After adding one, deploy again |
| "The API answered 503" or `database: error` | Supabase is paused, or its password changed |
