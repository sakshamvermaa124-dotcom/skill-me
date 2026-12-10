"""
Short in-memory cache for the heaviest admin GET endpoints.

Turso bills (and on the free plan, blocks the account) by rows read. On 10 Dec the admin
dashboard numbers (/api/admin/stats) read ~32,000 rows per load and were loaded 10 times in a
few minutes: more than a whole day of student traffic. The admin panel reloads them after many
actions, so the same answer was being recomputed again and again.

Rules:
- Only the endpoints in _CACHED, only GET, only 200 responses, for TTL_SECONDS.
- Keyed by a hash of the X-Admin-Key header + path + query: a hit can only go to a caller who
  already got that exact answer with that key, so the cache can't bypass require_admin.
- Any admin write (POST/PUT/PATCH/DELETE under /api/admin) empties the cache, so the refresh
  the panel does right after an action always shows the change.
- Registered inside CORSMiddleware (see main.py), so cached answers still get CORS headers.
"""
import hashlib
import re
import time

from starlette.requests import Request
from starlette.responses import Response

TTL_SECONDS = 60
_CACHED = re.compile(r"^/api/admin/(stats|email/stats|students/\d+/profile)$")
_WRITES = {"POST", "PUT", "PATCH", "DELETE"}
_store: dict[tuple, tuple[float, bytes, dict, str | None]] = {}


def clear() -> None:
    _store.clear()


def _key(request: Request) -> tuple:
    admin_key = request.headers.get("x-admin-key") or ""
    return (hashlib.sha256(admin_key.encode()).hexdigest(), request.url.path, request.url.query)


async def admin_cache_middleware(request: Request, call_next):
    path = request.url.path
    if request.method in _WRITES:
        response = await call_next(request)
        if path.startswith("/api/admin"):
            clear()
        return response
    if request.method != "GET" or not _CACHED.match(path) or not request.headers.get("x-admin-key"):
        return await call_next(request)

    key = _key(request)
    hit = _store.get(key)
    if hit and time.monotonic() - hit[0] < TTL_SECONDS:
        _, body, headers, media_type = hit
        return Response(body, status_code=200, headers={**headers, "X-Admin-Cache": "hit"},
                        media_type=media_type)

    response = await call_next(request)
    if response.status_code != 200:
        return response
    body = b"".join([chunk async for chunk in response.body_iterator])
    headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
    _store[key] = (time.monotonic(), body, headers, response.media_type)
    return Response(body, status_code=200, headers=headers, media_type=response.media_type)
