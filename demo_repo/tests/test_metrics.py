import pytest

from sales_report import column_summary, revenue_spread


def test_column_summary(orders):
    assert column_summary(orders) == {"order_id": 6.0, "units": 12.0, "unit_price": 90.0}


def test_revenue_spread(orders):
    spread = revenue_spread(orders)
    assert spread.name == "spread"
    assert spread["units"] == pytest.approx(4 / 3)
    assert spread["unit_price"] == pytest.approx(20.0)
