-- What the timer did in the last 6 hours, newest first (docs/hosting.md). status_code should
-- be 200 (GitHub, for the data updates, may answer 204). content says what an alerts pass
-- did, or gives GitHub's answer when it started an update.

select
  to_char(r.created at time zone 'Europe/London', 'Dy DD Mon HH24:MI:SS') as answered,
  r.status_code,
  coalesce(r.content, r.error_msg) as content
from net._http_response r
order by r.created desc
limit 80;
