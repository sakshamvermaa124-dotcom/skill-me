"""
Short in-memory cache for the heaviest admin GET endpoints.

Turso bills (and on the free plan, blocks the account) by rows read. On 10 Dec the admin
dashboard numbers (/api/admin/stats) read ~32,000 rows per load and were loaded 10 times in a
few minutes: more than a whole day of student traffic. The admin panel reloads them after many
actions, so the same answer was being recomputed again and again.

Rules:
- Only the endpoints in _RULES (each with its own lifetime), only GET, only 200 responses.
- Keyed by a hash of the X-Admin-Key header + path + query: a hit can only go to a caller who
  already got that exact answer with that key, so the cache can't bypass require_admin.
- Any admin write (POST/PUT/PATCH/DELETE under /api/admin) empties the cache, so the refresh
  the panel does right after an action always shows the change. The exception is _READ_ONLY_POSTS:
  POSTs that only read (they take a long list of ids in the body), so they keep the cache.
- Registered inside CORSMiddleware (see main.py), so cached answers still get CORS headers.
"""
import hashlib
import re
import time

from starlette.requests import Request
from starlette.responses import Response

TTL_SECONDS = 60
# (path pattern, seconds). All of these are whole-table counts or scans whose answer barely moves
# between two clicks; any admin write still empties the cache at once. Measured on production,
# 10 Dec (Turso rows per uncached load):
_RULES = [
    (re.compile(r"^/api/admin/stats$"), 300),                     # Overview: ~18,000 warm
    (re.compile(r"^/api/admin/email/stats$"), TTL_SECONDS),       # has its own 10-min cache too
    (re.compile(r"^/api/admin/students/\d+/profile$"), TTL_SECONDS),
    (re.compile(r"^/api/admin/students/status-counts$"), TTL_SECONDS),  # 2,339, on every Students load
    (re.compile(r"^/api/admin/reminders/preview$"), 120),         # 10,741
    (re.compile(r"^/api/admin/analytics/data-quality$"), 300),    # 5,443
]
_MAX_ENTRIES = 500
_WRITES = {"POST", "PUT", "PATCH", "DELETE"}
# POSTs that change nothing. Recovery's "who would get a reminder" check used to empty the
# whole cache (5-min dashboard numbers included) every time someone opened the send dialog.
_READ_ONLY_POSTS = {"/api/admin/activation/preview"}
_store: dict[tuple, tuple[float, bytes, dict, str | None]] = {}


def clear() -> None:
    _store.clear()


def _ttl(path: str) -> int | None:
    for pattern, seconds in _RULES:
        if pattern.match(path):
            return seconds
    return None


def _key(request: Request) -> tuple:
    admin_key = request.headers.get("x-admin-key") or ""
    return (hashlib.sha256(admin_key.encode()).hexdigest(), request.url.path, request.url.query)


async def admin_cache_middleware(request: Request, call_next):
    path = request.url.path
    if request.method in _WRITES:
        response = await call_next(request)
        if path.startswith("/api/admin") and not (request.method == "POST" and path in _READ_ONLY_POSTS):
            clear()
        return response
    ttl = _ttl(path) if request.method == "GET" else None
    if ttl is None or not request.headers.get("x-admin-key"):
        return await call_next(request)

    key = _key(request)
    hit = _store.get(key)
    if hit and time.monotonic() - hit[0] < ttl:
        _, body, headers, media_type = hit
        return Response(body, status_code=200, headers={**headers, "X-Admin-Cache": "hit"},
                        media_type=media_type)

    response = await call_next(request)
    if response.status_code != 200:
        return response
    body = b"".join([chunk async for chunk in response.body_iterator])
    headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
    if len(_store) >= _MAX_ENTRIES:  # many filter combinations: start over rather than grow
        _store.clear()
    _store[key] = (time.monotonic(), body, headers, response.media_type)
    return Response(body, status_code=200, headers=headers, media_type=response.media_type)
