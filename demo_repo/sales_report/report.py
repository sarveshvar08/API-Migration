"""Revenue reporting."""

import pandas as pd


def add_revenue(orders):
    """Return a copy of the table with a revenue column."""
    result = orders.copy()
    result["revenue"] = result["units"] * result["unit_price"]
    return result


def is_chronological(orders):
    """True when the orders are listed from oldest to newest."""
    dates = pd.Index(pd.to_datetime(orders["date"]))
    # Equal dates are allowed; going backwards is not.
    return bool(dates.is_monotonic)


def daily_revenue(orders):
    """Total revenue per day, sorted by date."""
    with_revenue = add_revenue(orders)
    return with_revenue.groupby("date")["revenue"].sum().sort_index()
