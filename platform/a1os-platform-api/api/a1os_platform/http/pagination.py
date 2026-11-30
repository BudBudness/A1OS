"""Bounded pagination parsing and parameterized SQL fragments."""


def page_params(request, default_limit=None, max_limit=500):
    """Return normalized ``(limit, offset)`` values from a request."""
    limit = default_limit
    raw_limit = request.query_params.get("limit")
    if raw_limit is not None:
        try:
            limit = int(raw_limit)
        except (TypeError, ValueError):
            limit = default_limit
    try:
        offset = int(request.query_params.get("offset", "0"))
    except (TypeError, ValueError):
        offset = 0
    if limit is not None:
        limit = max(0, min(limit, max_limit))
    return limit, max(offset, 0)


def pagination_sql(limit, offset):
    """Return a SQL pagination fragment and values to bind to it."""
    if limit is not None:
        return " LIMIT ? OFFSET ?", [limit, offset]
    if offset:
        return " OFFSET ?", [offset]
    return "", []
