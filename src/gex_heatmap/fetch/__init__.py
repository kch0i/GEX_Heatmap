"""Read-only quote fetcher for a user's local OpenD instance."""
from .opend import FetchError, fetch_snapshot, open_quote_client

__all__ = ["FetchError", "fetch_snapshot", "open_quote_client"]
