"""Coinbase's CSV exports, and the round trips in them: pounds into USDC and back (spec
section 40). Pure functions, no I/O.

Only rows that move USDC are read. Names, addresses and other coins are never returned.
"""

import csv
import hashlib
import re
from bisect import bisect_left, bisect_right
from collections import Counter, deque
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from statistics import median

BUY, SELL, IN, OUT = "buy", "sell", "in", "out"
ZERO = Decimal(0)
DUST = Decimal("0.000001")  # the smallest amount of USDC there is
SAME_SALE = timedelta(minutes=10)  # an order filled in parts is one sale
NEAR = timedelta(minutes=60)  # "around a release"
# A trip counts as a Coinbase price swing if its price gave this much more than GBP/USD did.
# Half of the 0.5% Eddy looks for, fixed before any of his trades were seen.
SWING = Decimal("0.0025")

# USDC that only changes place inside Coinbase, so it is still there to be sold.
INTERNAL = {
    "exchange deposit", "exchange withdrawal", "pro deposit", "pro withdrawal",
    "prime deposit", "prime withdrawal", "cash to savings", "savings to cash", "transfer",
    "deposit", "withdrawal",
}  # fmt: skip
ARRIVES = ("receive", "reward", "income", "interest", "earn", "rebate", "credit", "refund")
LEAVES = ("send", "sent", "spend", "subscription", "donation", "debit")

NUMBER = r"([\d,]*\.?\d+)"
TRADE_NOTE = re.compile(rf"^(?:Bought|Sold) {NUMBER} (\w+) for \D?{NUMBER} (\w+)", re.I)
CONVERT_NOTE = re.compile(rf"^Converted {NUMBER} (\w+) to {NUMBER} (\w+)", re.I)


class UnknownFile(ValueError):
    """The file is not one of the exports this knows."""


@dataclass(frozen=True)
class Move:
    """USDC bought with pounds, sold for pounds, or coming in or going out another way."""

    key: str  # the same row in a later export gets the same key
    at: datetime
    kind: str
    usdc: Decimal
    gbp: Decimal | None = None  # paid or received, after the fee
    fee: Decimal | None = None
    source: str = "history"  # or "pro", the old Coinbase Pro
    gbp_usd: Decimal | None = None  # the market's rate then, filled in later


@dataclass
class Parsed:
    moves: list[Move] = field(default_factory=list)
    unread: Counter[str] = field(default_factory=Counter)  # USDC rows not understood, by type


def _number(text: str) -> Decimal | None:
    digits = re.sub(r"[^\d.eE+-]", "", text or "")
    try:
        return Decimal(digits) if digits else None
    except InvalidOperation:
        return None


def _time(text: str) -> datetime:
    text = text.strip().removesuffix(" UTC").removesuffix("Z")
    at = datetime.fromisoformat(text)
    return at.astimezone(UTC) if at.tzinfo else at.replace(tzinfo=UTC)


def _key(*parts: object) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:40]


def parse_export(text: str) -> Parsed:
    """The USDC moves in one CSV: a transaction history, or a Coinbase Pro account or fills
    report. The header row can come after a few lines about the account."""
    rows = [r for r in csv.reader(text.lstrip("\ufeff").splitlines()) if r]
    for i, row in enumerate(rows):
        names = [c.strip() for c in row]
        for wanted, parse in (
            ({"Timestamp", "Transaction Type", "Asset", "Quantity Transacted"}, _history),
            ({"trade id", "product", "side", "created at", "total"}, _pro_fills),
            ({"type", "time", "amount", "amount/balance unit", "trade id"}, _pro_account),
        ):
            if wanted <= set(names):
                return parse([dict(zip(names, r, strict=False)) for r in rows[i + 1 :]])
    raise UnknownFile("This is not a Coinbase transaction history or Coinbase Pro report.")


def _history(rows: list[dict[str, str]]) -> Parsed:
    out, seen = Parsed(), Counter()
    for row in rows:
        kind, asset = row.get("Transaction Type", "").strip(), row.get("Asset", "").strip()
        notes = row.get("Notes") or ""
        if asset != "USDC" and "USDC" not in notes:
            continue
        try:
            move = _history_move(row, kind.lower(), asset, notes)
        except (ValueError, ArithmeticError):
            move = None
        if move is None:
            out.unread[kind or "no type"] += 1
        elif move.kind != "internal":
            # Older exports have no ID, so two equal rows are told apart by counting them.
            row_id = row.get("ID") or (row["Timestamp"], kind, asset, row["Quantity Transacted"])
            seen[row_id] += 1
            out.moves.append(replace(move, key=_key("history", row_id, seen[row_id])))
    return out


def _history_move(row: dict[str, str], kind: str, asset: str, notes: str) -> Move | None:
    at = _time(row["Timestamp"])
    quantity = _number(row["Quantity Transacted"])
    if not quantity:
        return None
    usdc = abs(quantity)
    if asset == "USDC" and kind in INTERNAL:
        return Move("", at, "internal", usdc)

    def column(*starts: str) -> Decimal | None:
        name = next((n for n in row for s in starts if n.startswith(s)), None)
        value = _number(row[name]) if name else None
        return None if value is None else abs(value)

    if note := CONVERT_NOTE.match(notes):
        sold, sold_asset, bought, bought_asset = note.groups()
        if (sold_asset, bought_asset) == ("GBP", "USDC"):
            return Move("", at, BUY, _number(bought), _number(sold))
        if (sold_asset, bought_asset) == ("USDC", "GBP"):
            return Move("", at, SELL, _number(sold), _number(bought))
        if sold_asset == "USDC":
            return Move("", at, OUT, _number(sold))
        return Move("", at, IN, _number(bought)) if bought_asset == "USDC" else None

    words = set(kind.split())
    if words & {"buy", "sell"}:
        buying = "buy" in words
        note = TRADE_NOTE.match(notes)
        if asset != "USDC":  # another coin, paid for in USDC
            if note is None or note[4] != "USDC":
                return None
            return Move("", at, OUT if buying else IN, _number(note[3]))
        other = note[4] if note else row.get("Price Currency") or row.get("Spot Price Currency")
        if other != "GBP":
            return Move("", at, IN if buying else OUT, usdc) if other else None
        fee = column("Fees", "GBP Fees")
        in_pounds = (row.get("Price Currency") or row.get("Spot Price Currency")) == "GBP"
        total = column("Total", "GBP Total") if in_pounds else None
        gbp = total or (_number(note[3]) if note else None)
        return Move("", at, BUY if buying else SELL, usdc, gbp, fee if in_pounds else None) if (
            gbp
        ) else None  # fmt: skip

    if asset != "USDC":
        return None
    if quantity < 0 or any(w in kind for w in LEAVES):
        return Move("", at, OUT, usdc)
    return Move("", at, IN, usdc) if any(w in kind for w in ARRIVES) else None


def _pro_fills(rows: list[dict[str, str]]) -> Parsed:
    out = Parsed()
    for row in rows:
        product = row["product"]
        if "USDC" not in product:
            continue
        try:
            at, buying = _time(row["created at"]), row["side"].upper() == "BUY"
            size, total = abs(_number(row["size"])), abs(_number(row["total"]))
            fee = _number(row.get("fee", ""))
        except (ValueError, TypeError, KeyError):
            out.unread[f"fill of {product}"] += 1
            continue
        key = _key("pro", row["trade id"], product)
        if product == "USDC-GBP":
            out.moves.append(Move(key, at, BUY if buying else SELL, size, total, fee, "pro"))
        elif product.startswith("USDC-"):
            out.moves.append(Move(key, at, IN if buying else OUT, size, source="pro"))
        else:  # another coin, paid for in USDC
            out.moves.append(Move(key, at, OUT if buying else IN, total, source="pro"))
    return out


def _pro_account(rows: list[dict[str, str]]) -> Parsed:
    """One row per currency: a trade is a row for each side and one for the fee, which share
    their trade and order id."""
    out, trades = Parsed(), {}
    for row in rows:
        kind, unit = row["type"].strip().lower(), row["amount/balance unit"]
        amount = _number(row["amount"])
        if kind in ("match", "fee") and amount is not None:
            trade = trades.setdefault((row["trade id"], row.get("order id")), {"at": row["time"]})
            name = unit if kind == "match" else f"fee {unit}"
            trade[name] = trade.get(name, ZERO) + amount
        elif unit == "USDC" and amount and kind not in ("deposit", "withdrawal"):
            # "conversion" (dollars to USDC) and "rebate"
            key = _key("pro", row["time"], kind, amount)
            out.moves.append(
                Move(key, _time(row["time"]), IN if amount > 0 else OUT, abs(amount), source="pro")
            )
    for (trade_id, _), t in trades.items():
        usdc = t.get("USDC")
        if not usdc:
            continue
        other = next(k for k in (*t, "") if k not in ("at", "USDC") and not k.startswith("fee "))
        product = f"USDC-{other}" if other in ("GBP", "EUR", "USD") else f"{other}-USDC"
        # The fills report has the same key, so a trade in both reports is stored once.
        key, at = _key("pro", trade_id, product), _time(t["at"])
        if other == "GBP":
            fee = abs(t.get("fee GBP", ZERO))
            gbp = abs(t["GBP"] - fee)  # the fee comes on top of a buy and off a sale
            out.moves.append(Move(key, at, BUY if usdc > 0 else SELL, abs(usdc), gbp, fee, "pro"))
        else:
            usdc += t.get("fee USDC", ZERO)
            out.moves.append(Move(key, at, IN if usdc > 0 else OUT, abs(usdc), source="pro"))
    return out


@dataclass(frozen=True)
class Trip:
    """One sale of USDC for pounds, with the purchases that it used up."""

    opened: datetime  # the first of those purchases
    closed: datetime
    held: timedelta  # average, weighted by amount
    usdc: Decimal
    paid: Decimal
    received: Decimal
    fees: Decimal
    # What the same USDC would have made at the market's GBP/USD rate, without costs. None if
    # the rate is missing for any part, for example at a weekend.
    from_pound: Decimal | None

    @property
    def profit(self) -> Decimal:
        return self.received - self.paid

    @property
    def percent(self) -> Decimal:
        return self.profit / self.paid * 100

    @property
    def from_coinbase(self) -> Decimal | None:
        """The rest: Coinbase's price being better or worse than the market's, less fees."""
        return None if self.from_pound is None else self.profit - self.from_pound

    @property
    def swing(self) -> bool | None:
        extra = self.from_coinbase
        return None if extra is None else extra >= SWING * self.paid


@dataclass(frozen=True)
class Record:
    trips: list[Trip]  # oldest first
    open_usdc: Decimal  # bought with pounds and not sold yet
    open_paid: Decimal
    unmatched_usdc: Decimal  # sold for pounds, but not bought with pounds in these files
    moved_out: Decimal  # bought with pounds, then sent away or swapped for another coin


@dataclass
class _Lot:
    at: datetime
    usdc: Decimal
    paid: Decimal | None  # None: it came in another way, so what it cost is not known
    fee: Decimal
    gbp_usd: Decimal | None

    def take(self, usdc: Decimal) -> "_Lot":
        """Split off a part of this lot."""
        share = usdc / self.usdc
        paid = None if self.paid is None else self.paid * share
        part = _Lot(self.at, usdc, paid, self.fee * share, self.gbp_usd)
        self.usdc -= usdc
        self.fee -= part.fee
        if self.paid is not None:
            self.paid -= part.paid
        return part


def _use(lots: deque[_Lot], usdc: Decimal) -> list[_Lot]:
    """Take USDC from the oldest lots first. Gives less when there is not enough."""
    parts = []
    while usdc > DUST and lots:
        part = lots[0].take(min(usdc, lots[0].usdc))
        parts.append(part)
        usdc -= part.usdc
        if lots[0].usdc <= DUST:
            lots.popleft()
    return parts


def round_trips(moves: Iterable[Move]) -> Record:
    """Match each sale with the oldest USDC still held (first in, first out)."""
    order = {IN: 0, BUY: 0, SELL: 1, OUT: 1}  # within one second, it arrives before it leaves
    lots: deque[_Lot] = deque()
    sales: list[list[tuple[Move, list[_Lot]]]] = []
    unmatched = moved_out = ZERO
    last: Move | None = None
    for m in sorted(moves, key=lambda m: (m.at, order[m.kind], m.key)):
        if m.kind in (BUY, IN):
            paid = m.gbp if m.kind == BUY else None
            lots.append(_Lot(m.at, m.usdc, paid, m.fee or ZERO, m.gbp_usd))
        elif m.kind == OUT:
            moved_out += sum((p.usdc for p in _use(lots, m.usdc) if p.paid is not None), ZERO)
        else:
            parts = [p for p in _use(lots, m.usdc) if p.paid is not None]
            missing = m.usdc - sum((p.usdc for p in parts), ZERO)
            unmatched += missing if missing > DUST else ZERO
            if last and last.kind == SELL and m.at - last.at <= SAME_SALE:
                sales[-1].append((m, parts))
            else:
                sales.append([(m, parts)])
        last = m
    held = [x for x in lots if x.paid is not None]
    return Record(
        trips=[t for fills in sales if (t := _trip(fills))],
        open_usdc=sum((x.usdc for x in held), ZERO),
        open_paid=sum((x.paid for x in held), ZERO),
        unmatched_usdc=unmatched,
        moved_out=moved_out,
    )


def _trip(fills: Sequence[tuple[Move, list[_Lot]]]) -> Trip | None:
    pairs = [(m, p) for m, parts in fills for p in parts]
    usdc = sum((p.usdc for _, p in pairs), ZERO)
    paid = sum((p.paid for _, p in pairs), ZERO)
    if usdc <= DUST or paid <= 0:
        return None
    seconds = sum(float(p.usdc) * (m.at - p.at).total_seconds() for m, p in pairs)
    market = None
    if all(m.gbp_usd and p.gbp_usd for m, p in pairs):
        market = sum((p.usdc / m.gbp_usd - p.usdc / p.gbp_usd for m, p in pairs), ZERO)
    return Trip(
        opened=min(p.at for _, p in pairs),
        closed=max(m.at for m, _ in pairs),
        held=timedelta(seconds=seconds / float(usdc)),
        usdc=usdc,
        paid=paid,
        received=sum((m.gbp * p.usdc / m.usdc for m, p in pairs), ZERO),
        fees=sum((p.fee + (m.fee or ZERO) * p.usdc / m.usdc for m, p in pairs), ZERO),
        from_pound=market,
    )


@dataclass(frozen=True)
class Group:
    trips: int
    won: int
    profit: Decimal
    percent: Decimal  # the middle trip, in percent
    held: timedelta  # the middle trip


def tally(trips: Sequence[Trip]) -> Group | None:
    if not trips:
        return None
    return Group(
        trips=len(trips),
        won=sum(t.profit > 0 for t in trips),
        profit=sum((t.profit for t in trips), ZERO),
        percent=median(t.percent for t in trips),
        held=median(t.held for t in trips),
    )


def near(releases: Sequence[tuple[datetime, str]], at: datetime) -> list[str]:
    """The events released within an hour of this moment. `releases` is sorted by time."""
    low = bisect_left(releases, at - NEAR, key=lambda r: r[0])
    high = bisect_right(releases, at + NEAR, key=lambda r: r[0])
    return sorted({name for _, name in releases[low:high]})
