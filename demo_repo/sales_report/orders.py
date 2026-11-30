"""Creating and extending the orders table."""

import pandas as pd

COLUMNS = ["order_id", "date", "product", "units", "unit_price"]


def build_orders(rows):
    """Build an orders table from a list of dicts."""
    # Fixing the column order keeps reports consistent.
    return pd.DataFrame(rows, columns=COLUMNS)


def add_order(orders, order):
    """Return a new table with one extra order at the bottom."""
    # The original table is left untouched.
    return orders.append(order, ignore_index=True)


def order_id_index(orders):
    """Return the order ids as an integer index."""
    ids = []
    for value in orders["order_id"]:
        ids.append(int(value))  # plain list append, not a pandas call
    # Order ids must always be 64-bit integers.
    return pd.Int64Index(ids, name="order_id")
