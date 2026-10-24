from stats.group import count_by


def status_report(orders):
    """Lines like 'paid: 3', sorted by status."""
    counts = count_by(orders, "status")
    return [f"{status}: {n}" for status, n in sorted(counts.items())]
