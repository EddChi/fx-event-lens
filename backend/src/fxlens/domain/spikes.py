"""Pretend trades on Coinbase's own USDC-GBP price spikes (spec section 39). Pure, no I/O.

An order to buy USDC waits 0.5% below the normal price. When a large order empties the book,
the price runs through it for a moment, and the USDC is sold back at the normal price.

The rules were fixed on 29 Dec 2026 by a study of every trade since April 2021, before the
first pretend trade. Do not tune them here: a changed rule needs a new record.

- Normal price: the median close of the last 30 minutes with a trade, worked out on the hour.
- The order only counts as filled when the price goes 0.05% past it, because one minute's low
  does not show who was first in the queue at that price.
- Selling back waits at the normal price of the moment the order was filled, and needs the
  price to go one tick past it, in a later minute. After 24 hours it is sold at the last price.
"""

from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import ROUND_DOWN, ROUND_HALF_EVEN, Decimal
from statistics import median

from fxlens.domain.price_alerts import PriceBar

STAKE = Decimal(1000)  # pounds in each trade
BELOW = Decimal("0.005")
PAST = Decimal("0.0005")
FEE = Decimal("0.00001")  # 0.001%, Coinbase's fee for taking an order; waiting orders are free
TICK = Decimal("0.0001")
CLOSES, FEWEST_CLOSES = 30, 10
HOLD = timedelta(hours=24)
MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class Order:
    """The order waiting to buy, moved every hour."""

    set_at: datetime
    normal: Decimal
    price: Decimal


@dataclass(frozen=True)
class SpikeTrade:
    bought_at: datetime  # start of the minute
    buy_price: Decimal
    target: Decimal  # the normal price it waits to sell at
    sold_at: datetime | None = None
    sell_price: Decimal | None = None
    reached: bool | None = None  # False: sold after 24 hours without getting back to normal

    @property
    def profit(self) -> Decimal | None:
        """In pounds on STAKE, after fees."""
        if self.sell_price is None:
            return None
        back = STAKE * (1 - FEE) / self.buy_price * self.sell_price * (1 - FEE)
        return (back - STAKE).quantize(Decimal("0.01"))


@dataclass(frozen=True)
class Outcome:
    closed: list[SpikeTrade]
    open: SpikeTrade | None
    order: Order | None


def hour_of(ts: datetime) -> datetime:
    return ts.replace(minute=0, second=0, microsecond=0)


def make_order(at: datetime, closes: Sequence[Decimal]) -> Order | None:
    """The order for the hour starting `at`, from the closes before it."""
    if len(closes) < FEWEST_CLOSES:
        return None
    normal = Decimal(median(closes)).quantize(TICK, ROUND_HALF_EVEN)
    return Order(at, normal, (normal * (1 - BELOW)).quantize(TICK, ROUND_DOWN))


def replay(
    bars: Sequence[PriceBar], begin: datetime, end: datetime, position: SpikeTrade | None
) -> Outcome:
    """Go through the minutes in [begin, end), oldest first. `bars` must also hold the
    minutes before `begin` that its first order is worked out from. The answer does not
    depend on how a stretch of time is cut into passes."""
    closes: deque[tuple[datetime, Decimal]] = deque(maxlen=CLOSES)
    closed: list[SpikeTrade] = []
    order: Order | None = None
    hour: datetime | None = None

    def new_hour(ts: datetime) -> None:
        nonlocal order, hour
        if hour_of(ts) != hour:
            hour = hour_of(ts)
            order = make_order(hour, [c for t, c in closes if t >= hour - HOLD])

    def sell(at: datetime, price: Decimal, reached: bool) -> None:
        nonlocal position
        assert position is not None
        closed.append(replace(position, sold_at=at, sell_price=price, reached=reached))
        position = None

    for bar in bars:
        if bar.ts >= end:
            break
        new_hour(bar.ts)
        if bar.ts >= begin:
            just_sold = False
            if position is not None and bar.ts > position.bought_at:
                deadline = position.bought_at + HOLD
                if bar.ts > deadline:
                    # The last trade before the deadline, or this one if there was none.
                    last = closes[-1] if closes and closes[-1][0] > position.bought_at else None
                    sell(deadline, last[1] if last else bar.open, False)
                elif bar.high >= position.target + TICK:
                    sell(bar.ts, position.target, True)
                    just_sold = True
            if position is None and not just_sold and order is not None:
                if bar.low <= order.price * (1 - PAST):
                    position = SpikeTrade(bar.ts, order.price, order.normal)
        closes.append((bar.ts, bar.close))
    if end > begin:
        new_hour(end - MINUTE)
    return Outcome(closed, position, order)
