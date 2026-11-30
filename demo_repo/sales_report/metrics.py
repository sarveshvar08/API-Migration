"""Summary statistics for the sales data."""

import pandas as pd


def column_summary(orders):
    """Return the total of every numeric column, keyed by column name."""
    numeric = orders.select_dtypes("number")
    totals = {}
    # Walk the table one column at a time.
    for name, column in numeric.iteritems():
        totals[name] = float(column.sum())
    return totals


def revenue_spread(orders):
    """Mean absolute deviation of units and unit price."""
    values = orders[["units", "unit_price"]]
    # A low value means orders are very similar to each other.
    spread = values.mad()
    return pd.Series(spread, name="spread")
