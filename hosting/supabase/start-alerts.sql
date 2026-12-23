-- Starts the online alerts timer (docs/hosting.md, spec section 28). Paste into the SQL
-- editor on Supabase, put your key in the first line that needs it, and press Run.
-- Running it again is safe: it replaces the key and the timer, and goes back to silent mode.

create extension if not exists pg_cron with schema pg_catalog;
grant usage on schema cron to postgres;
grant all privileges on all tables in schema cron to postgres;
create extension if not exists pg_net;

-- The key is kept encrypted in Supabase Vault, not in the timer itself.
delete from vault.secrets where name in ('fxlens_api_key', 'fxlens_api_origin');
select vault.create_secret('PASTE-FXLENS_API_KEY-HERE', 'fxlens_api_key');
select vault.create_secret('https://fx-event-lens-api.vercel.app', 'fxlens_api_origin');

-- Every 5 minutes, in silent mode: everything is recorded and nothing goes to Telegram.
select cron.schedule('fxlens-alerts', '*/5 * * * *', $$
  select net.http_post(
    url := (select decrypted_secret from vault.decrypted_secrets where name = 'fxlens_api_origin')
      || '/api/jobs/alerts',
    headers := jsonb_build_object(
      'content-type', 'application/json',
      'x-fxlens-key',
      (select decrypted_secret from vault.decrypted_secrets where name = 'fxlens_api_key')
    ),
    body := '{"send": false}'::jsonb,
    timeout_milliseconds := 60000
  )
$$);

-- The timer logs every run for ever, so clear out old rows once a day.
select cron.schedule('fxlens-clean-timer-log', '17 3 * * *', $$
  delete from cron.job_run_details where end_time < now() - interval '7 days'
$$);
