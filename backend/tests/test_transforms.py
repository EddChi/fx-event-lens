from decimal import Decimal as D

from fxlens.domain.transforms import (
    TRANSFORMS,
    annualised_pct_change,
    diff,
    pct_change,
    published,
    surprise,
)


def test_pct_change_month_on_month():
    assert pct_change(D("326.031"), D("325.031")) == D("0.3077")


def test_published_figure_is_rounded_once():
    # Retail sales of December 2024 as first published: 0.4499%, which Census gave as 0.4.
    # Rounding to 0.45 on the way would make it 0.5.
    assert published(pct_change(D("729191"), D("725925")), "% m/m") == D("0.4")


def test_diff_in_level():
    assert diff(D("159526"), D("159407")) == D("119")


def test_adp_change_is_stored_in_thousands():
    # September 2026: FRED gives ADP in single persons, the report said 90,000 more jobs.
    func, unit = TRANSFORMS["diff_thousands"]
    assert published(func(D("132889000"), D("132799000")), unit) == D("90")


def test_job_openings_are_the_level_to_the_nearest_ten_thousand():
    # September 2026: 7,523 thousand, which calendars write as 7.52M.
    func, unit = TRANSFORMS["openings"]
    assert published(func(D("7523"), D("7190")), unit) == D("7520")


def test_annualised_quarterly_change():
    # 0.946% in a quarter is about 3.84% at an annual rate.
    assert annualised_pct_change(D("23770.976"), D("23548.210")) == D("3.8380")


def test_jobless_claims_are_the_level_in_thousands():
    func, unit = TRANSFORMS["claims"]
    assert func(D("214000"), D("220000")) == D("214")
    assert surprise(D("214"), D("222"), unit) == D("-8")
