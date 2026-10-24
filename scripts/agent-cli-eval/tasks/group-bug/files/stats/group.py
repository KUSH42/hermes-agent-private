from itertools import groupby


def count_by(rows, key):
    """Return {key value: number of rows with that value}."""
    return {k: len(list(g)) for k, g in groupby(rows, key=lambda r: r[key])}


def sum_by(rows, key, field):
    """Return {key value: sum of field over the rows with that value}."""
    return {k: sum(r[field] for r in g) for k, g in groupby(rows, key=lambda r: r[key])}
