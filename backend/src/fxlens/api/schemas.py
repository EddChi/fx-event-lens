"""Response models. Prices, values and pips are floats in JSON; times are UTC ISO strings."""

from datetime import date, datetime, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class UpcomingEvent(BaseModel):
    release_at_utc: datetime
    currency: str
    title: str
    impact: str  # high, medium, low or holiday
    forecast: str | None
    previous: str | None
    event_code: str | None  # set when we track this event, links to its history
    occurrence_id: int | None
    source: str  # forexfactory, seed, fred or ons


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
    actual_published: float | None  # actual rounded as the agency publishes it
    forecast: float | None  # from the calendar snapshots, only since they began (spec 20)
    surprise: float | None  # actual_published minus forecast
    previous: float | None
    unit: str | None
    metrics: Metrics | None  # None until `fxlens compute reactions` has run
    shared_with: list[str]  # names of other tracked events out in the same minute


class EventHistory(BaseModel):
    code: str
    name: str
    currency: str
    impact: str
    release_time_local: time
    release_tz: str
    time_verified: bool
    total: int  # past releases stored, more than `releases` may hold
    oldest_at_utc: datetime | None  # the first of them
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


class EventChoice(BaseModel):
    code: str
    name: str
    currency: str


class BacktestRule(BaseModel):
    entry: int
    exit: int
    mode: str  # follow, fade, buy_usd or sell_usd
    min_move: float


class BacktestTrade(BaseModel):
    event_code: str
    release_at_utc: datetime
    side: str | None  # long, short, or None when no trade was taken
    signal: float | None  # mid move at entry, pips
    entry_price: float | None
    exit_price: float | None
    gross: float | None  # pips before costs
    net: float | None  # pips after the spread
    skipped: str | None


class BacktestSummary(BaseModel):
    releases: int
    trades: int
    wins: int
    total_net: float | None
    mean_net: float | None
    median_net: float | None
    mean_gross: float | None
    mean_cost: float | None
    best: float | None
    worst: float | None
    t_score: float | None  # mean net / standard error; under about 2 could well be luck


class Backtest(BaseModel):
    pair: str
    event: str | None  # None means every event in the pair's currencies
    events: list[EventChoice]  # what can be chosen for this pair
    rule: BacktestRule
    trades: list[BacktestTrade]
    summary: BacktestSummary
    no_candles: int


class GridCell(BaseModel):
    entry: int
    exit: int
    summary: BacktestSummary | None  # None when the entry is not before the exit


class BacktestGrid(BaseModel):
    pair: str
    event: str | None
    mode: str
    min_move: float
    entries: list[int]  # rows, earliest first
    exits: list[int]  # columns, earliest first
    cells: list[GridCell]  # row by row


class SurpriseTrades(BaseModel):
    exit: int  # minutes after the release; the entry is 1 minute after it
    mean_net: float | None  # pips, after the spread
    t_score: float | None


class SurpriseGroup(BaseModel):
    name: str
    releases: int
    right_t1: int  # the pair went the way the surprise pointed
    moved_t1: int  # out of the moves that were not zero
    right_t60: int
    moved_t60: int
    trades: list[SurpriseTrades]


class SurpriseStudy(BaseModel):
    """What followed when the figure was above or below its forecast (spec section 32)."""

    code: str
    pair: str
    releases: int  # with a result, a forecast and prices
    no_surprise: int  # of them, exactly as forecast
    groups: list[SurpriseGroup]  # empty for an event that is not part of the study


class ExpectTally(BaseModel):
    """How often something happened. "holds" when it is unlikely to be luck and both halves
    of the releases show it, "luck" when it could be, "few" below 30 releases."""

    hits: int
    of: int
    verdict: Literal["holds", "luck", "few"]


class ExpectSize(BaseModel):
    releases: int
    typical: float  # pips after 60 minutes, ignoring direction: half were smaller
    most: float  # 8 in 10 were no larger


class ExpectBigger(BaseModel):
    larger_from: float  # surprises of at least this size count as the larger half
    after_smaller: float | None  # typical move after 60 minutes, pips
    after_larger: float | None
    verdict: Literal["holds", "luck", "few"]


class ExpectSurprises(BaseModel):
    beats: int  # figures above forecast that moved the pair in the first minute
    beats_up: int  # the event's currency gained after them
    misses: int
    misses_down: int
    right_t1: ExpectTally  # the currency went the way the surprise pointed
    right_t60: ExpectTally
    bigger: ExpectBigger | None


class EventExpect(BaseModel):
    """What past releases say to expect (spec section 35). Directions are the event's own
    currency, not the pair."""

    code: str
    pair: str
    name: str
    currency: str
    releases: int
    since: datetime | None
    recent: ExpectSize | None  # since 2025
    all_years: ExpectSize | None
    shared: int  # releases out in the same minute as another tracked event
    stands_out: ExpectTally  # the half hour after moved more than the half hour before
    up_t60: ExpectTally
    surprises: ExpectSurprises | None  # None for an event without past forecasts


class EventSummary(BaseModel):
    code: str
    name: str
    currency: str
    impact: str
    releases: int  # past releases since 2025 (fxlens/recent.py)
    last_release_at_utc: datetime | None
    reactions: int  # past releases with a 60 minute move for the pair
    median_size_t60: float | None  # median of the 60 minute move ignoring direction, pips
    median_range_60: float | None


class SpreadMinute(BaseModel):
    minute: int  # minutes from the release
    median: float | None  # pips, over the releases with a spread at that minute
    widest: float | None
    releases: int


class SpreadRelease(BaseModel):
    occurrence_id: int
    release_at_utc: datetime
    normal: float | None  # median spread T - 29 to T - 5 minutes
    at_release: float | None  # close of the minute before the release
    at_1: float | None
    at_5: float | None
    at_15: float | None
    peak: float | None  # widest T + 1 to T + 15
    peak_minute: int | None
    back_to_normal: int | None  # minutes after the release, None if not by T + 60


class EventSpread(BaseModel):
    code: str
    pair: str
    releases: int  # releases with enough data
    normal: float | None  # medians over those releases
    peak: float | None
    back_to_normal: float | None
    not_back: int  # releases still wide at T + 60
    minutes: list[SpreadMinute]
    by_release: list[SpreadRelease]  # newest first


class ReleasePath(BaseModel):
    occurrence_id: int
    release_at_utc: datetime
    moves: list[float | None]  # pips from the price before the release, one per minute


class EventPaths(BaseModel):
    code: str
    pair: str
    first_minute: int  # minutes from the release of the first value in `moves`
    releases: list[ReleasePath]  # newest first


class PaperRuleIn(BaseModel):
    event: str
    pair: str = "GBP_USD"
    mode: str = Field("follow", pattern="^(follow|fade|buy_usd|sell_usd)$")
    entry: int = Field(1, ge=-20)  # negative: before the release, buy_usd and sell_usd only
    exit: int = Field(60, ge=1)
    min_move: float = Field(5.0, ge=0, le=500)


class PaperTradeOut(BaseModel):
    release_at_utc: datetime
    side: str | None  # long, short, or None when no trade was taken
    signal: float | None
    entry_price: float | None
    exit_price: float | None
    gross: float | None
    net: float | None
    skipped: str | None
    message_sent_at: datetime | None  # None: recorded too late to announce, or not sent


class PaperRuleOut(BaseModel):
    id: int
    event_code: str
    event_name: str
    pair: str
    rule: BacktestRule
    description: str
    created_at: datetime
    stopped_at: datetime | None
    summary: BacktestSummary
    trades: list[PaperTradeOut]  # newest first


class PaperSaved(BaseModel):
    created: bool  # False: the same rule was already being watched
    rule: PaperRuleOut


class SpikeOrder(BaseModel):
    set_at: datetime
    normal: float
    price: float


class SpikeTradeOut(BaseModel):
    bought_at: datetime  # start of the minute
    buy_price: float
    target: float  # the normal price it waits to sell at
    sold_at: datetime | None  # None: still open
    sell_price: float | None
    reached: bool | None  # False: sold after 24 hours, not back at normal
    profit: float | None  # pounds on the stake, after fees


class Spikes(BaseModel):
    since: datetime
    stake: float  # pounds in each trade
    checked_to: datetime | None  # None: no pass has run yet
    order: SpikeOrder | None  # the order waiting to buy; None while a trade is open
    trades: list[SpikeTradeOut]  # newest first


class OutlookSide(BaseModel):
    month: date  # its first day
    inflation: float
    jobless: float
    pull: float  # 1.5 x inflation, minus unemployment above its 5 year average


class OutlookCheck(BaseModel):
    weeks: int
    due: date
    dollar: float | None  # the dollar's gain against the pound by then, as a fraction
    right: bool | None  # None: not known yet


class OutlookCallOut(BaseModel):
    week: date
    decided_at: datetime
    view: str  # dollars, pounds or neither
    us: OutlookSide
    uk: OutlookSide
    checks: list[OutlookCheck]


class OutlookHitRate(BaseModel):
    weeks: int
    right: float  # in the study, 2017 to 2026
    usual: float
    chance: float
    live_right: int  # calls stored as they were made
    live_of: int


class OutlookPast(BaseModel):
    start: date
    view: str
    dollar: float | None  # None: still running when the study was made


class Outlook(BaseModel):
    since: date | None  # when the newest call's view began
    calls: list[OutlookCallOut]  # newest first
    hit_rates: list[OutlookHitRate]
    history: list[OutlookPast]  # newest first, worked out afterwards


class PriceAlertIn(BaseModel):
    """A level (price) or a fast move (percent and minutes), never both."""

    market: str = "USDC-GBP"
    direction: Literal["up", "down", "either"]
    price: Decimal | None = Field(None, gt=0, lt=1000, decimal_places=6)
    percent: Decimal | None = Field(None, gt=0, lt=100, decimal_places=2)
    minutes: int | None = None

    @model_validator(mode="after")
    def one_kind(self) -> "PriceAlertIn":
        move = (self.percent, self.minutes)
        if self.price is not None and move != (None, None):
            raise ValueError("send a price, or percent and minutes, not both")
        if self.price is None and None in move:
            raise ValueError("send a price, or both percent and minutes")
        return self


class PriceAlertOut(BaseModel):
    id: int
    market: str
    direction: str
    price: float | None  # set for a level
    percent: float | None  # set, with minutes, for a fast move
    minutes: int | None
    created_at: datetime
    done: bool  # a level that has gone off; a move alert stays on
    last_hit_at: datetime | None  # the minute the price was there
    last_price: float | None
    last_sent_at: datetime | None


class TradesIn(BaseModel):
    text: str = Field(max_length=4_000_000)  # one CSV; the host takes at most 4.5 MB


class TradesImported(BaseModel):
    added: int
    known: int  # stored before
    unread: dict[str, int]  # USDC rows not understood, by transaction type


class TradeTrip(BaseModel):
    opened: datetime  # the first purchase that this sale used up
    closed: datetime
    held_hours: float  # average, weighted by amount
    usdc: float
    paid: float  # pounds
    received: float
    fees: float
    profit: float
    percent: float
    from_pound: float | None  # the part GBP/USD explains; None without a market rate
    from_coinbase: float | None  # the rest of the profit
    bought_near: list[str]  # events released within an hour of the purchase
    sold_near: list[str]


class TradeGroup(BaseModel):
    heading: str
    name: str
    trips: int
    won: int
    profit: float
    percent: float  # the middle trip
    held_hours: float  # the middle trip


class TradeHolding(BaseModel):
    usdc: float
    paid: float
    worth: float | None  # at the last stored GBP/USD price
    priced_at: datetime | None


class TradesOut(BaseModel):
    """Eddy's own Coinbase trades (spec section 40)."""

    first: datetime | None
    last: datetime | None
    imported_at: datetime | None
    total: TradeGroup | None
    fees: float
    holding: TradeHolding | None
    unmatched_usdc: float  # sold for pounds, not bought with pounds in these files
    moved_out_usdc: float
    waiting: int  # trades whose market rate is still to be looked up
    groups: list[TradeGroup]
    trips: list[TradeTrip]  # newest first
