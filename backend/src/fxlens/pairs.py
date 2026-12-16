"""The currency pairs the tool covers, and which events each one follows.

A pair only gets price windows and reactions for events in its own currencies, so
EUR/USD follows the US events and not the BoE. Both pairs have a pip of 0.0001.
"""

PAIRS: dict[str, frozenset[str]] = {
    "GBP_USD": frozenset({"GBP", "USD"}),
    "EUR_USD": frozenset({"EUR", "USD"}),
}
DEFAULT_PAIR = "GBP_USD"


def label(pair: str) -> str:
    """GBP_USD -> GBP/USD."""
    return pair.replace("_", "/")
