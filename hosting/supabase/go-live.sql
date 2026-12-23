-- Switches the online alerts from silent to live: from now on they go to Telegram.
-- Stop the alerts on the Mac first, or every message arrives twice (docs/hosting.md).
-- To go back to silent, run it again with true and false swapped.

select cron.alter_job(
  job_id := jobid,
  command := replace(command, '{"send": false}', '{"send": true}')
)
from cron.job
where jobname = 'fxlens-alerts';

-- Should show "send": true.
select jobname, schedule, active, substring(command from '"send": \w+') as mode
from cron.job
where jobname = 'fxlens-alerts';
