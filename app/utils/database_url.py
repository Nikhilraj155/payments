from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def asyncpg_engine_args(database_url: str) -> tuple[str, dict]:
    """Return SQLAlchemy asyncpg URL/connect_args, translating sslmode for asyncpg."""

    parts = urlsplit(database_url)
    scheme = parts.scheme
    if "+" not in scheme:
        scheme = f"{scheme}+asyncpg"
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    sslmode = query.pop("sslmode", None)
    normalized_url = urlunsplit(
        (scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
    )
    connect_args = {}
    if sslmode and sslmode not in {"disable", "allow"}:
        connect_args["ssl"] = True
    return normalized_url, connect_args
