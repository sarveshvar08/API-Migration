# pandas 2.0 - removed deprecated APIs

Notes for upgrading from pandas 1.5.x.

## Removal of `DataFrame.append`

`DataFrame.append` has been removed. Use `pandas.concat` instead. A dict that
was appended with `ignore_index=True` must first be wrapped in a one-row
DataFrame: `df.append(row, ignore_index=True)` becomes
`pd.concat([df, pd.DataFrame([row])], ignore_index=True)`.

## Removal of `DataFrame.iteritems`

`DataFrame.iteritems` has been removed. Use `DataFrame.items`, which takes the
same arguments and yields the same (column name, Series) pairs.

## Removal of `Index.is_monotonic`

The `Index.is_monotonic` property has been removed. Use
`Index.is_monotonic_increasing` instead.

## Removal of `Int64Index`

`pandas.Int64Index` has been removed. Use `pandas.Index` with an explicit
dtype: `pd.Int64Index(values, name=n)` becomes
`pd.Index(values, dtype="int64", name=n)`.

## Removal of `DataFrame.mad`

`DataFrame.mad` (mean absolute deviation) has been removed. Compute it
directly: `df.mad()` becomes `(df - df.mean()).abs().mean()`.
