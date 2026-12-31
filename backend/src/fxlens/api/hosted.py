"""The API as it runs online (docs/hosting.md, spec section 27).

Same app as `fxlens serve`, but every request must carry the shared key that the Cloudflare
Worker adds, because the host's own address is public. Without FXLENS_API_KEY it refuses to
start, so a missing setting cannot leave the data open.

It also has the address that Supabase Cron calls every 5 minutes to send the alerts (spec
section 28). `fxlens serve` does not have it: there, `fxlens alerts watch` does that work.
"""

from dataclasses import asdict
from datetime import datetime
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from fxlens.api.app import create_app, get_now
from fxlens.config import (
    load_api_key,
    load_oanda_settings,
    load_site_url,
    load_telegram_settings,
)
from fxlens.debrief import oanda_prepare
from fxlens.paper import oanda_quotes
from fxlens.price_alerts import market_minutes
from fxlens.sources.coinbase import CoinbaseClient
from fxlens.sources.forexfactory import fetch_this_week
from fxlens.sources.oanda import OandaClient
from fxlens.sources.telegram import TelegramClient
from fxlens.summaries import oanda_bars
from fxlens.timed_alerts import run_pass


class AlertsJob(BaseModel):
    send: bool = False  # false is silent mode: record everything, send nothing


def add_jobs(app: FastAPI) -> None:
    @app.post("/api/jobs/alerts")
    def alerts(
        job: AlertsJob, request: Request, now: Annotated[datetime, Depends(get_now)]
    ) -> JSONResponse:
        """One alerts pass. Answers 500 with the reasons if any part of it failed."""
        try:
            oanda = load_oanda_settings()
            telegram = load_telegram_settings() if job.send else None
        except RuntimeError as err:
            raise HTTPException(503, str(err).split(".")[0]) from None
        if telegram is not None and not telegram.chat_id:
            raise HTTPException(503, "TELEGRAM_CHAT_ID is not set")
        client = OandaClient(oanda.api_url, oanda.api_token)
        result = run_pass(
            request.app.state.engine,
            None if telegram is None else TelegramClient(telegram.bot_token, telegram.chat_id).send,
            fetch_this_week,
            oanda_bars(client),
            oanda_quotes(client),
            market_minutes(CoinbaseClient(), client),
            now,
            oanda_prepare(request.app.state.engine, client),
            load_site_url(),
        )
        return JSONResponse(
            status_code=500 if result.errors else 200,
            content={"mode": "live" if job.send else "silent", **asdict(result)},
        )


app = create_app(api_key=load_api_key())
add_jobs(app)
