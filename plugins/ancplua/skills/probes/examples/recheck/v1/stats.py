"""A small module as it was reviewed."""

def mean(xs):
    return sum(xs) / len(xs)


def first(xs, n):
    return xs[:n]


def ordered(xs):
    return sorted(xs, key=lambda x: x or 0)
