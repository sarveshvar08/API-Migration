from sales_report import add_revenue, daily_revenue, is_chronological


def test_add_revenue(orders):
    result = add_revenue(orders)
    assert list(result["revenue"]) == [20.0, 80.0, 360.0]
    assert "revenue" not in orders.columns


def test_is_chronological(orders):
    assert is_chronological(orders) is True


def test_is_not_chronological(orders):
    assert is_chronological(orders.iloc[::-1]) is False


def test_daily_revenue(orders):
    assert daily_revenue(orders).to_dict() == {"2026-01-01": 100.0, "2026-01-02": 360.0}
