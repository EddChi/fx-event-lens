"""Decide which headlines are about a currency, by keyword. Finnhub tags forex news only
loosely, so /api/news?ccy=GBP filters on words in the headline and summary instead.
"""

import re

KEYWORDS: dict[str, tuple[str, ...]] = {
    "GBP": (
        "GBP", "sterling", "pound", "cable", "Bank of England", "BoE", "Bailey",
        "UK", "U.K.", "Britain", "British", "gilt", "gilts",
    ),
    "USD": (
        "USD", "dollar", "Fed", "FOMC", "Federal Reserve", "Powell", "Treasury", "Treasuries",
        "US", "U.S.", "nonfarm", "payrolls",
    ),
    "EUR": (
        "EUR", "euro", "euros", "eurozone", "euro zone", "euro area", "ECB",
        "European Central Bank", "Lagarde", "Bund", "Bunds", "Germany", "German",
    ),
}  # fmt: skip

# Region names for the tag next to each headline, in display order.
REGIONS = (("USD", "US"), ("GBP", "UK"), ("EUR", "Eurozone"))


def _pattern(words: tuple[str, ...]) -> re.Pattern[str]:
    # Lookarounds instead of \b so that "U.S." matches. Short all-caps words (UK, US, BoE)
    # are case sensitive so that "us" or "uk" inside normal text do not match.
    exact = [w for w in words if len(w) <= 4 and any(c.isupper() for c in w[1:])]
    loose = [w for w in words if w not in exact]

    def alt(ws):
        return "|".join(re.escape(w) for w in sorted(ws, key=len, reverse=True))

    edge_l, edge_r = r"(?<![A-Za-z0-9])", r"(?![A-Za-z0-9])"
    parts = []
    if exact:
        parts.append(f"{edge_l}(?:{alt(exact)}){edge_r}")
    if loose:
        parts.append(f"(?i:{edge_l}(?:{alt(loose)}){edge_r})")
    return re.compile("|".join(parts))


PATTERNS = {ccy: _pattern(words) for ccy, words in KEYWORDS.items()}


def mentions(text: str, currency: str) -> bool:
    pattern = PATTERNS.get(currency.upper())
    return bool(pattern and pattern.search(text))


def region(text: str) -> str | None:
    """Which economies a headline is about, for example "US", "UK", "US and UK" or
    "US, UK and Eurozone". None if it mentions none of them."""
    found = [name for ccy, name in REGIONS if mentions(text, ccy)]
    if not found:
        return None
    if len(found) == 1:
        return found[0]
    return ", ".join(found[:-1]) + " and " + found[-1]
