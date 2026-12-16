"""Response models. Prices, values and pips are floats in JSON; times are UTC ISO strings."""

from datetime import datetime, time

from pydantic import BaseModel


class UpcomingEvent(BaseModel):
    release_at_utc: datetime
    currency: str
    title: str
    impact: str  # high, medium, low or holiday
    forecast: str | None
    previous: str | None
    event_code: str | None  # set when we track this event, links to its history
    occurrence_id: int | None
    source: str  # forexfactory or seed


class Metrics(BaseModel):
    instrument: str
    pips_t1: float | None
    pips_t5: float | None
    pips_t15: float | None
    pips_t60: float | None
    max_up_60: float | None
    max_down_60: float | None
    range_60: float | None
    null_reason: str | None
    computed_at: datetime


class PastRelease(BaseModel):
    occurrence_id: int
    release_at_utc: datetime
    actual: float | None
    forecast: float | None
    previous: float | None
    unit: str | None
    metrics: Metrics | None  # None until `fxlens compute reactions` has run


class EventHistory(BaseModel):
    code: str
    name: str
    currency: str
    impact: str
    release_time_local: time
    release_tz: str
    time_verified: bool
    releases: list[PastRelease]


class CandleOut(BaseModel):
    ts_utc: datetime  # candle start time
    o: float
    h: float
    l: float  # noqa: E741
    c: float
    bid_c: float | None
    ask_c: float | None
    volume: int
    complete: bool


class Window(BaseModel):
    occurrence_id: int
    event_code: str
    release_at_utc: datetime
    instrument: str
    granularity: str
    candles: list[CandleOut]


class NewsOut(BaseModel):
    id: str
    published_at_utc: datetime
    headline: str
    summary: str | None
    source: str
    url: str | None
    category: str | None
    region: str | None  # US, UK, US and UK, or None (keyword match on the headline)
    sentiment: str | None  # positive, negative or neutral (FinBERT), None if not scored
    sentiment_score: float | None  # the model's probability for that label


class RunOut(BaseModel):
    command: str
    finished_at: datetime
    summary: str | None


class Health(BaseModel):
    database: str
    last_runs: list[RunOut]
