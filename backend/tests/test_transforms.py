from decimal import Decimal as D

from fxlens.domain.transforms import annualised_pct_change, diff, pct_change


def test_pct_change_month_on_month():
    assert pct_change(D("326.031"), D("325.031")) == D("0.31")


def test_diff_in_level():
    assert diff(D("159526"), D("159407")) == D("119")


def test_annualised_quarterly_change():
    # 0.946% in a quarter is about 3.84% at an annual rate.
    assert annualised_pct_change(D("23770.976"), D("23548.210")) == D("3.84")
