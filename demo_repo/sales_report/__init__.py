"""A small sales-report package used as the migration demo target."""

from .metrics import column_summary, revenue_spread
from .orders import add_order, build_orders, order_id_index
from .report import add_revenue, daily_revenue, is_chronological

__all__ = [
    "add_order",
    "add_revenue",
    "build_orders",
    "column_summary",
    "daily_revenue",
    "is_chronological",
    "order_id_index",
    "revenue_spread",
]
