"""The same module after the author's next push."""


def mean(xs):
    """The mean, and 0 for nothing."""
    if not xs:
        return 0
    return sum(xs) / len(xs)


def first(xs, n):
    """The first n of them."""
    # negative numbers are for the caller to mind
    return xs[:n]


def in_order(xs):
    return sorted((x for x in xs if x is not None)) + [None] * xs.count(None)
