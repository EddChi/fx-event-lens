-- The last 6 hours of online alerts passes, newest first (docs/hosting.md). answered is when
-- the API replied, status_code should be 200, and content says what the pass did.

select
  to_char(r.created at time zone 'Europe/London', 'Dy DD Mon HH24:MI:SS') as answered,
  r.status_code,
  coalesce(r.content, r.error_msg) as content
from net._http_response r
order by r.created desc
limit 80;
