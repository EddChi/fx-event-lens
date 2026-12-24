-- Starts the "Update hosted data" workflow on GitHub on time (docs/hosting.md, spec section
-- 28), because GitHub's own schedule can be hours late. Paste into the SQL editor on
-- Supabase, put in your GitHub token and press Run. Needs start-alerts.sql to have run
-- first. Running it again is safe: it replaces the token and the timer.

-- A fine-grained token for this one repository, with only "Actions: Read and write".
delete from vault.secrets where name = 'github_actions_token';
select vault.create_secret('PASTE-GITHUB-TOKEN-HERE', 'github_actions_token');

-- 09:37, 16:37 and 21:37 UK time. The timer runs in UTC, so it wakes at both the winter and
-- the summer hour, and the last line lets only the right one through.
select cron.schedule('fxlens-updates', '37 8,9,15,16,20,21 * * *', $$
  select net.http_post(
    url := 'https://api.github.com/repos/EddChi/fx-event-lens/actions/workflows/update.yml/dispatches',
    headers := jsonb_build_object(
      'accept', 'application/vnd.github+json',
      'content-type', 'application/json',
      'user-agent', 'fxlens-timer',
      'authorization', 'Bearer ' ||
        (select decrypted_secret from vault.decrypted_secrets where name = 'github_actions_token')
    ),
    body := '{"ref": "main"}'::jsonb,
    timeout_milliseconds := 30000
  )
  where to_char(now() at time zone 'Europe/London', 'HH24') in ('09', '16', '21')
$$);
