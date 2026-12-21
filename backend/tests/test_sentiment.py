"""Headline sentiment with a stand-in scorer. The real FinBERT model is never loaded here."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import insert, select
from typer.testing import CliRunner

from fxlens.db.models import NewsItem, NewsSentiment
from fxlens.domain.news_filter import region
from fxlens.sentiment import MODEL, compute_sentiment

NOW = datetime(2026, 12, 16, 10, 0, tzinfo=UTC)


class FakeScorer:
    def __init__(self, label="neutral"):
        self.label = label
        self.seen: list[str] = []

    def __call__(self, texts):
        self.seen += list(texts)
        return [("negative", 0.8) if "falls" in t else (self.label, 0.55) for t in texts]


def add_news(engine, *headlines):
    with engine.begin() as conn:
        for i, h in enumerate(headlines):
            conn.execute(
                insert(NewsItem).values(
                    id=f"{h[:10]}-{i}", published_at_utc=NOW - timedelta(minutes=i),
                    headline=h, summary=None, source="Wire", url=None, category="forex",
                    fetched_at=NOW,
                )
            )  # fmt: skip


def stored(engine):
    with engine.connect() as conn:
        return {
            h: (label, float(score), model)
            for h, label, score, model in conn.execute(
                select(
                    NewsItem.headline, NewsSentiment.label, NewsSentiment.score, NewsSentiment.model
                ).join(NewsSentiment, NewsSentiment.news_id == NewsItem.id)
            )
        }


def test_scores_each_headline_once(engine):
    add_news(engine, "Sterling falls after weak UK data", "Fed holds rates")
    scorer = FakeScorer()
    result = compute_sentiment(engine, scorer, NOW)
    assert result.scored == 2
    assert result.counts == {"positive": 0, "negative": 1, "neutral": 1}
    assert stored(engine) == {
        "Sterling falls after weak UK data": ("negative", 0.8, MODEL),
        "Fed holds rates": ("neutral", 0.55, MODEL),
    }
    add_news(engine, "Dollar firms")
    again = compute_sentiment(engine, scorer, NOW)
    assert again.scored == 1  # only the new headline
    assert scorer.seen[-1] == "Dollar firms"


def test_rescore_updates_existing_labels(engine):
    add_news(engine, "Fed holds rates")
    compute_sentiment(engine, FakeScorer("neutral"), NOW)
    result = compute_sentiment(engine, FakeScorer("positive"), NOW, rescore=True)
    assert result.scored == 1
    assert stored(engine)["Fed holds rates"][0] == "positive"


def test_batches_cover_every_headline(engine):
    add_news(engine, *[f"Headline {i}" for i in range(70)])
    scorer = FakeScorer()
    assert compute_sentiment(engine, scorer, NOW).scored == 70
    assert len(scorer.seen) == 70


def test_unknown_label_is_an_error(engine):
    add_news(engine, "Fed holds rates")
    with pytest.raises(ValueError, match="unknown label"):
        compute_sentiment(engine, lambda texts: [("LABEL_0", 0.9)] * len(texts), NOW)


@pytest.mark.parametrize(
    ("headline", "expected"),
    [
        ("Sterling slips before Bank of England", "UK"),
        ("Fed's Powell signals patience", "US"),
        ("Pound gains against the dollar", "US and UK"),
        ("Oil steady in quiet trade", None),
        ("ECB's Lagarde says rates are in a good place", "Eurozone"),
        ("Euro slips as German factory orders fall", "Eurozone"),
        ("Dollar firm against euro and pound", "US, UK and Eurozone"),
        ("Europe's stocks open higher", None),  # "Europe" is not the euro area
    ],
)
def test_region(headline, expected):
    assert region(headline) == expected


def test_cli_without_the_optional_install(monkeypatch, tmp_path):
    from sqlalchemy import create_engine

    from fxlens.cli import app
    from fxlens.db.models import Base
    from fxlens.sentiment import SentimentNotInstalled

    url = f"sqlite:///{tmp_path / 't.db'}"
    Base.metadata.create_all(create_engine(url))
    monkeypatch.setenv("DATABASE_URL", url)

    def missing():
        raise SentimentNotInstalled('pip install -e ".[sentiment]"')

    monkeypatch.setattr("fxlens.cli.finbert_scorer", missing)
    result = CliRunner().invoke(app, ["compute", "sentiment"])
    assert result.exit_code == 2
    assert ".[sentiment]" in result.output


def test_update_runs_sentiment_when_installed(engine, seeds_dir, tmp_path):
    from fxlens.seed import run_seed
    from fxlens.update import run_update

    run_seed(engine, seeds_dir)
    add_news(engine, "Sterling falls after weak UK data")
    results = run_update(
        engine, tmp_path, NOW, fetch_calendar=None, finnhub=None, fred=None, oanda=None,
        sentiment=FakeScorer,
    )  # fmt: skip
    step = next(r for r in results if r.step == "sentiment")
    assert step.ok
    assert step.message == "1 headlines scored (0 positive, 1 negative, 0 neutral)"
