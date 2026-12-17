"""Shared Flask extensions (rate limiter).

Storage: set RATELIMIT_STORAGE_URI (e.g. redis://localhost:6379) in production when running more
than one gunicorn worker; the default in-memory store keeps counters per worker only.
Client IP: the app runs behind a reverse proxy, so ProxyFix (see app.py) trusts
TRUSTED_PROXY_COUNT forwarded hops (default 1). Set it to 0 if the API is exposed directly.
"""
import os

from flask import request
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address


def email_or_ip() -> str:
    """Rate-limit key: the email in the JSON body when present, otherwise the client IP."""
    body = request.get_json(silent=True) or {}
    ident = body.get("email") or body.get("identifier")
    if isinstance(ident, str) and ident.strip():
        return "email:" + ident.strip().lower()
    return get_remote_address()


limiter = Limiter(
    key_func=get_remote_address,
    storage_uri=os.getenv("RATELIMIT_STORAGE_URI", "memory://"),
    headers_enabled=True,
    strategy="fixed-window",
)
