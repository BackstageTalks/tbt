"""Shared bounds for capturing and independently replaying Fortuna evidence."""

MAX_EVENTS = 200
MAX_CATEGORIES = 12
MAX_CATALOG_REQUESTS = 1 + MAX_CATEGORIES  # One index plus linked categories.
MAX_TOTAL_REQUESTS = MAX_CATALOG_REQUESTS + MAX_EVENTS
MAX_ARCHIVE_BYTES = 24 * 1024 * 1024


def valid_navigation_counts(calls, catalogs, details):
    """Require exactly reconciled counters of bounded top-level navigations."""
    return (
        type(calls) is int and 1 <= calls <= MAX_TOTAL_REQUESTS
        and type(catalogs) is int and 1 <= catalogs <= MAX_CATALOG_REQUESTS
        and type(details) is int and 0 <= details <= MAX_EVENTS
        and calls == catalogs + details
    )
