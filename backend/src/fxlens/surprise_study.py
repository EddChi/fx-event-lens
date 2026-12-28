"""`fxlens study surprises`: read the stored releases, forecasts and prices for
domain/surprise_study.py. Read-only."""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import Engine, select

from fxlens.backtest import _utc, load_quotes
from fxlens.db.models import EventOccurrence
from fxlens.domain.backtest import Quote, Rule, first_minute, quote_at, simulate
from fxlens.domain.reactions import ONE_DP, PIP
from fxlens.domain.surprise_study import EXITS, Case, Study, study
from fxlens.domain.transforms import surprise

# Chosen before any result was seen. The surveys, PPI, JOLTS and ADP are not part of the question.
STUDY_EVENTS = ("US_NFP", "US_CPI", "US_PCE", "US_GDP", "US_RETAIL")


def run_study(engine: Engine, event_code: str, pair: str, now: datetime) -> tuple[Study, int]:
    """The study, and how many releases with a surprise have no prices around them."""
    cases, no_prices = [], 0
    last = timedelta(minutes=max(EXITS))
    with engine.connect() as conn:
        for occ in conn.execute(
            select(EventOccurrence).where(
                EventOccurrence.event_code == event_code,
                EventOccurrence.actual.is_not(None),
                EventOccurrence.forecast.is_not(None),
            )
        ).mappings():
            t0 = _utc(occ["release_at_utc"])
            if t0 + last > now:
                continue
            gap = surprise(occ["actual"], occ["forecast"], occ["unit"])
            # A higher figure should help the dollar, so that is the side taken.
            mode = "buy_usd" if gap > 0 else "sell_usd"
            rules = {x: Rule(1, x, mode) for x in EXITS}
            start = t0 + timedelta(minutes=first_minute(Rule(1, max(EXITS))))
            quotes = load_quotes(conn, pair, start, t0 + last)
            base = _mid(quotes, t0)
            if base is None:
                no_prices += 1
                continue
            moves = [
                None if (m := _mid(quotes, t0 + timedelta(minutes=n))) is None
                else ((m - base) / PIP).quantize(ONE_DP)
                for n in (1, 60)
            ]  # fmt: skip
            trades = {x: simulate(quotes, t0, r) for x, r in rules.items()}
            cases.append(Case(t0, gap, moves[0], moves[1], trades))
    return study(cases), no_prices


def _mid(quotes: list[Quote], t: datetime) -> Decimal | None:
    q = quote_at(quotes, t)
    return None if q is None else q.mid
