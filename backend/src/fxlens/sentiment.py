"""`fxlens compute sentiment`: label each stored headline positive, negative or neutral.

The model is FinBERT (https://huggingface.co/ProsusAI/finbert), a BERT model fine-tuned on
the Financial PhraseBank. Its weights are CC BY-NC-SA 4.0 (non-commercial); they are
downloaded by the transformers library on first use and never committed here. It needs the
optional install: pip install -e ".[sentiment]".

Only the headline is scored. The label describes the headline's tone, not its effect on
GBP/USD: a positive US headline often strengthens the dollar, so GBP/USD falls. The API pairs
the label with which economy the headline is about (see domain/news_filter.py).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Engine, and_, select

from fxlens.db.models import NewsItem, NewsSentiment
from fxlens.db.session import upsert

MODEL = "ProsusAI/finbert"
LABELS = ("positive", "negative", "neutral")
BATCH = 32

# Takes headlines, returns (label, probability) for each, in the same order.
Scorer = Callable[[Sequence[str]], list[tuple[str, float]]]


class SentimentNotInstalled(RuntimeError):
    pass


def finbert_scorer(model: str = MODEL) -> Scorer:
    """Load FinBERT once. The first call downloads about 440 MB of weights."""
    try:
        from transformers import pipeline
    except ImportError:
        raise SentimentNotInstalled(
            'Sentiment needs the optional install. In backend/, run: pip install -e ".[sentiment]"'
        ) from None
    classify = pipeline("text-classification", model=model, truncation=True)

    def score(texts: Sequence[str]) -> list[tuple[str, float]]:
        return [(r["label"].lower(), float(r["score"])) for r in classify(list(texts))]

    return score


@dataclass(frozen=True)
class SentimentResult:
    scored: int
    counts: dict[str, int]


def compute_sentiment(
    engine: Engine, scorer: Scorer, now: datetime, model: str = MODEL, rescore: bool = False
) -> SentimentResult:
    """Score headlines that have no label from this model yet (all of them with rescore)."""
    with engine.connect() as conn:
        stmt = select(NewsItem.id, NewsItem.headline).order_by(NewsItem.published_at_utc)
        if not rescore:
            stmt = stmt.outerjoin(
                NewsSentiment,
                and_(NewsSentiment.news_id == NewsItem.id, NewsSentiment.model == model),
            ).where(NewsSentiment.news_id.is_(None))
        todo = conn.execute(stmt).all()

    counts = dict.fromkeys(LABELS, 0)
    for i in range(0, len(todo), BATCH):
        batch = todo[i : i + BATCH]
        results = scorer([headline for _, headline in batch])
        rows = []
        for (news_id, _), (label, prob) in zip(batch, results, strict=True):
            if label not in LABELS:
                raise ValueError(f"{model} returned an unknown label: {label!r}")
            counts[label] += 1
            rows.append(
                {
                    "news_id": news_id,
                    "model": model,
                    "label": label,
                    "score": Decimal(f"{prob:.4f}"),
                    "computed_at": now,
                }
            )
        with engine.begin() as conn:
            upsert(
                conn,
                NewsSentiment.__table__,
                rows,
                key=("news_id", "model"),
                update=["label", "score", "computed_at"],
            )
    return SentimentResult(len(todo), counts)
