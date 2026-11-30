import pytest

from sales_report import build_orders


@pytest.fixture
def orders():
    return build_orders(
        [
            {"order_id": 1, "date": "2026-01-01", "product": "pen", "units": 2, "unit_price": 10.0},
            {"order_id": 2, "date": "2026-01-01", "product": "book", "units": 4, "unit_price": 20.0},
            {"order_id": 3, "date": "2026-01-02", "product": "bag", "units": 6, "unit_price": 60.0},
        ]
    )
