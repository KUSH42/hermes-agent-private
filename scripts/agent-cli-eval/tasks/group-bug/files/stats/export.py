import csv
import io

from stats.group import sum_by


def revenue_csv(orders):
    """CSV with one row per customer and the sum of their order amounts."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["customer", "amount"])
    for customer, amount in sorted(sum_by(orders, "customer", "amount").items()):
        writer.writerow([customer, amount])
    return out.getvalue()
