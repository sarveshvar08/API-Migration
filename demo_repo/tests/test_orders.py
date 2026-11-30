from sales_report import add_order, build_orders, order_id_index
from sales_report.orders import COLUMNS


def test_build_orders(orders):
    assert list(orders.columns) == COLUMNS
    assert len(orders) == 3


def test_build_orders_empty():
    assert list(build_orders([]).columns) == COLUMNS


def test_add_order(orders):
    new = {"order_id": 4, "date": "2026-01-03", "product": "ink", "units": 1, "unit_price": 5.0}
    result = add_order(orders, new)
    assert len(result) == 4
    assert list(result.index) == [0, 1, 2, 3]
    assert result.iloc[-1].to_dict() == new
    assert len(orders) == 3


def test_order_id_index(orders):
    index = order_id_index(orders)
    assert list(index) == [1, 2, 3]
    assert index.name == "order_id"
    assert index.dtype == "int64"
