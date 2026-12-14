"""Shared HTTP session that retries brief vendor errors.

A 429 or a 5xx (for example a 504 Gateway Timeout from OANDA) and dropped connections
are retried up to 3 times, waiting about 1, 2 and 4 seconds, and honouring Retry-After.
Only GET requests are retried, and every vendor call here is a read.
"""

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

RETRY = Retry(
    total=3,
    backoff_factor=1,
    status_forcelist=(429, 500, 502, 503, 504),
    allowed_methods=frozenset({"GET"}),
    respect_retry_after_header=True,
    raise_on_status=False,  # after the last try, raise_for_status reports the real status
)


def retrying_session() -> requests.Session:
    session = requests.Session()
    adapter = HTTPAdapter(max_retries=RETRY)
    session.mount("https://", adapter)
    session.mount("http://", adapter)
    return session
