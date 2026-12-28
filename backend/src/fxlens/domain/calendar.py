"""Link Forex Factory calendar rows to our event codes, so an upcoming event can link to
its history. Matching is on (currency, title). Titles seen in a real snapshot on
14 Dec 2026 are marked "seen"; the others follow Forex Factory's usual naming and should
be checked when they first appear. A row that matches nothing simply has no event code.
"""

import re
from decimal import Decimal

FF_TITLES: dict[tuple[str, str], str] = {
    ("USD", "Non-Farm Employment Change"): "US_NFP",
    ("USD", "Unemployment Rate"): "US_NFP",
    ("USD", "Average Hourly Earnings m/m"): "US_NFP",
    ("USD", "CPI m/m"): "US_CPI",
    ("USD", "CPI y/y"): "US_CPI",
    ("USD", "Core CPI m/m"): "US_CPI",
    ("USD", "Federal Funds Rate"): "US_FOMC",
    ("USD", "FOMC Statement"): "US_FOMC",
    ("USD", "FOMC Press Conference"): "US_FOMC",
    ("USD", "FOMC Meeting Minutes"): "US_FOMC_MIN",  # seen 27 Dec 2026
    ("USD", "Core PCE Price Index m/m"): "US_PCE",
    ("USD", "Advance GDP q/q"): "US_GDP",
    ("USD", "Retail Sales m/m"): "US_RETAIL",  # seen
    ("USD", "Core Retail Sales m/m"): "US_RETAIL",  # seen
    ("USD", "PPI m/m"): "US_PPI",
    ("USD", "Core PPI m/m"): "US_PPI",
    ("USD", "JOLTS Job Openings"): "US_JOLTS",
    ("USD", "ADP Non-Farm Employment Change"): "US_ADP",
    ("USD", "Unemployment Claims"): "US_CLAIMS",  # seen
    ("USD", "ISM Manufacturing PMI"): "US_ISM_MFG",
    ("USD", "ISM Manufacturing Prices"): "US_ISM_MFG",
    ("USD", "ISM Services PMI"): "US_ISM_SVC",
    ("USD", "Prelim UoM Consumer Sentiment"): "US_UMICH",
    ("USD", "Prelim UoM Inflation Expectations"): "US_UMICH",
    ("USD", "CB Consumer Confidence"): "US_CB_CONF",
    ("GBP", "Official Bank Rate"): "UK_BOE",  # seen
    ("GBP", "Monetary Policy Summary"): "UK_BOE",  # seen
    ("GBP", "MPC Official Bank Rate Votes"): "UK_BOE",  # seen
    ("GBP", "CPI y/y"): "UK_CPI",  # seen
    ("GBP", "Core CPI y/y"): "UK_CPI",
    ("GBP", "GDP m/m"): "UK_GDP",
    ("GBP", "Unemployment Rate"): "UK_LABOUR",  # seen
    ("GBP", "Claimant Count Change"): "UK_LABOUR",
    ("GBP", "Average Earnings Index 3m/y"): "UK_LABOUR",  # seen
    ("GBP", "Retail Sales m/m"): "UK_RETAIL",  # seen
    ("GBP", "Core Retail Sales m/m"): "UK_RETAIL",
}


def event_code_for(currency: str, title: str) -> str | None:
    return FF_TITLES.get((currency.upper(), title.strip()))


# The one Forex Factory line per event whose forecast is saved on our releases: the line
# whose figure matches the actual we store (spec section 20). US_CPI stores CPI m/m from
# FRED, so its forecast is the "CPI m/m" line, not core or y/y. Events with no stored
# actual still get a forecast, so it can be shown beside the move.
HEADLINE_TITLES: dict[str, tuple[str, str]] = {
    "US_NFP": ("USD", "Non-Farm Employment Change"),
    "US_CPI": ("USD", "CPI m/m"),
    "US_FOMC": ("USD", "Federal Funds Rate"),
    "US_PCE": ("USD", "Core PCE Price Index m/m"),
    "US_GDP": ("USD", "Advance GDP q/q"),
    "US_RETAIL": ("USD", "Retail Sales m/m"),
    "US_PPI": ("USD", "PPI m/m"),
    "US_JOLTS": ("USD", "JOLTS Job Openings"),
    "US_ADP": ("USD", "ADP Non-Farm Employment Change"),
    "US_CLAIMS": ("USD", "Unemployment Claims"),
    "US_ISM_MFG": ("USD", "ISM Manufacturing PMI"),
    "US_ISM_SVC": ("USD", "ISM Services PMI"),
    "US_UMICH": ("USD", "Prelim UoM Consumer Sentiment"),
    "US_CB_CONF": ("USD", "CB Consumer Confidence"),
    "UK_BOE": ("GBP", "Official Bank Rate"),
    "UK_CPI": ("GBP", "CPI y/y"),
    "UK_GDP": ("GBP", "GDP m/m"),
    "UK_LABOUR": ("GBP", "Unemployment Rate"),
    "UK_RETAIL": ("GBP", "Retail Sales m/m"),
}

_HEADLINE_CODES = {line: code for code, line in HEADLINE_TITLES.items()}

# A figure as Forex Factory writes it: "0.3%", "-0.1%", "50K", "1.2M", "4.25%".
_FIGURE = re.compile(r"^(-?\d+(?:\.\d+)?)([%KMB]?)$")
# Payrolls, job openings and jobless claims are stored in thousands, so K is the unit and M is
# a thousand of them.
_SCALE = {"": 1, "%": 1, "K": 1, "M": 1000, "B": 1_000_000}


def headline_code(currency: str, title: str) -> str | None:
    """The event code if this calendar line is that event's headline line."""
    return _HEADLINE_CODES.get((currency.upper(), title.strip()))


def parse_figure(text: str) -> Decimal | None:
    """ "0.3%" -> 0.3, "50K" -> 50. None for anything else ("", "5-0-4", "<0.1%")."""
    match = _FIGURE.match(text.strip().replace(",", ""))
    if match is None:
        return None
    return Decimal(match.group(1)) * _SCALE[match.group(2)]
