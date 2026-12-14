"""Link Forex Factory calendar rows to our event codes, so an upcoming event can link to
its history. Matching is on (currency, title). Titles seen in a real snapshot on
14 Dec 2026 are marked "seen"; the others follow Forex Factory's usual naming and should
be checked when they first appear. A row that matches nothing simply has no event code.
"""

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
    ("USD", "Core PCE Price Index m/m"): "US_PCE",
    ("USD", "Advance GDP q/q"): "US_GDP",
    ("USD", "Retail Sales m/m"): "US_RETAIL",  # seen
    ("USD", "Core Retail Sales m/m"): "US_RETAIL",  # seen
    ("GBP", "Official Bank Rate"): "UK_BOE",  # seen
    ("GBP", "Monetary Policy Summary"): "UK_BOE",  # seen
    ("GBP", "MPC Official Bank Rate Votes"): "UK_BOE",  # seen
    ("GBP", "CPI y/y"): "UK_CPI",  # seen
    ("GBP", "Core CPI y/y"): "UK_CPI",
    ("GBP", "GDP m/m"): "UK_GDP",
    ("GBP", "Unemployment Rate"): "UK_LABOUR",  # seen
    ("GBP", "Claimant Count Change"): "UK_LABOUR",
    ("GBP", "Average Earnings Index 3m/y"): "UK_LABOUR",
}


def event_code_for(currency: str, title: str) -> str | None:
    return FF_TITLES.get((currency.upper(), title.strip()))
