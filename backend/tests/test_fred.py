"""The FRED key is part of the address, so it must not reach an error message."""

import traceback

import pytest
import requests
import responses

from fxlens.sources.fred import BASE_URL, FredClient

# In a variable, because a traceback quotes the lines of this file.
KEY = "k" + "3y"


@responses.activate
@pytest.mark.parametrize("answer", [{"status": 400}, {"body": requests.ConnectionError(KEY)}])
def test_errors_do_not_show_the_key(answer):
    responses.get(f"{BASE_URL}/release/dates", **answer)
    with pytest.raises(requests.RequestException) as caught:
        FredClient(KEY, session=requests.Session(), min_interval=0).get("release/dates", {})
    assert KEY not in "".join(traceback.format_exception(caught.value))
