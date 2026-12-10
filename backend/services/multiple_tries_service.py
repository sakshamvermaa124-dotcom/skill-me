"""
SkillMe — "Multiple tries": one person applying again under a different email.

Two applications belong to the same group when they use different emails but share any of:
  - a phone number   (last 10 digits; placeholders like 9876543210 are ignored)
  - a LinkedIn profile (the /in/<slug> part of the URL)
  - a full name        (case, spacing and punctuation ignored)
A college is never a match on its own (hundreds of applicants share one); a shared college is
only reported next to a name match, as "same name + college", because it makes that match stronger.
Applications with the same email (one person, several tracks) are allowed and are not a
"multiple try" by themselves, but they join the group of that email.

Database reads. Turso bills every row a query reads, so this never re-reads the whole students
table per page view. The matching fields live in memory:
  - first use, or every FULL_RESCAN_SECONDS (or the admin's Refresh): one scan, 1 row per student
  - otherwise, at most once per NEW_ROWS_CHECK_SECONDS: `WHERE id > <last id seen>`, a primary-key
    range, so it reads only the students who applied since (usually 0 to a few rows)
The full rescan is what picks up an edited phone/LinkedIn/name; deletions are dropped right away
(forget()). Group membership can therefore be up to FULL_RESCAN_SECONDS old for edits, but never
for new applicants (NEW_ROWS_CHECK_SECONDS). Statuses and names shown in the panel are always read
live, for the students on the page only.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections import defaultdict
from typing import NamedTuple
from urllib.parse import unquote

from db.database import db

FULL_RESCAN_SECONDS = 6 * 3600
NEW_ROWS_CHECK_SECONDS = 60
# A value shared by more emails than this is a placeholder ("NA", a company page, a shared office
# number), not one person: matching on it would glue unrelated people into one giant group.
MAX_EMAILS_PER_VALUE = 10

# Reasons, strongest first. The panel shows them in this order.
REASONS = ("phone", "linkedin", "name_college", "name")

_JUNK_PHONES = {"1234567890", "0123456789", "9876543210", "0987654321", "1234512345"}
_LINKEDIN_RE = re.compile(r"linkedin\.com/(?:in|pub)/([^/?#\s]+)", re.IGNORECASE)

_COLS = ("id, lower(trim(email)) AS email, first_name, last_name, phone, linkedin_url, college,"
         " COALESCE(is_test, 0) AS is_test")


class Keys(NamedTuple):
    email: str
    phone: str | None
    linkedin: str | None
    name: str | None
    college: str | None


def phone_key(phone: str | None) -> str | None:
    digits = re.sub(r"\D", "", phone or "")
    if len(digits) < 8:
        return None
    digits = digits[-10:]  # +91 98765 43210, 098765 43210 and 9876543210 are one number
    if digits in _JUNK_PHONES or len(set(digits)) <= 2:  # 9999999999, 9090909090
        return None
    return digits


def linkedin_key(url: str | None) -> str | None:
    m = _LINKEDIN_RE.search(unquote((url or "").strip()))
    if not m:
        return None  # "NA", "-", a company page: not a profile, so not evidence of anything
    slug = m.group(1).strip().lower()
    return slug if len(slug) >= 3 else None


def name_key(first: str | None, last: str | None) -> str | None:
    # Keep letters in any script, drop digits/punctuation, collapse spaces.
    n = re.sub(r"[\W\d_]+", " ", f"{first or ''} {last or ''}".lower())
    n = " ".join(n.split())
    return n if len(n) >= 5 and " " in n else None  # a lone first name is too common to match on


def college_key(college: str | None) -> str | None:
    c = re.sub(r"[\W_]+", " ", (college or "").lower()).strip()
    return c if len(c) >= 3 else None


def keys_of(row: dict) -> Keys:
    return Keys(
        email=(row.get("email") or "").strip().lower(),
        phone=phone_key(row.get("phone")),
        linkedin=linkedin_key(row.get("linkedin_url")),
        name=name_key(row.get("first_name"), row.get("last_name")),
        college=college_key(row.get("college")),
    )


def build_groups(rows: dict[int, Keys]) -> list[dict]:
    """Group students that are probably one person. Returns groups with 2+ different emails,
    newest attempt first: [{"ids": [...], "reasons": [...], "emails": n, "matched": {id: [...]}}].
    `reasons` covers the whole group; `matched` says what each application shares with another
    application under a different email (empty for a same-email row that only joined via its email)."""
    parent = {sid: sid for sid in rows}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    by_value: dict[tuple[str, str], list[int]] = defaultdict(list)
    for sid, k in rows.items():
        by_value[("email", k.email)].append(sid)
        for kind in ("phone", "linkedin", "name"):
            v = getattr(k, kind)
            if v:
                by_value[(kind, v)].append(sid)

    for (kind, _), ids in by_value.items():
        if len(ids) < 2:
            continue
        if kind != "email" and len({rows[i].email for i in ids}) > MAX_EMAILS_PER_VALUE:
            continue
        root = find(ids[0])
        for other in ids[1:]:
            r = find(other)
            if r != root:
                parent[r] = root

    clusters: dict[int, list[int]] = defaultdict(list)
    for sid in rows:
        clusters[find(sid)].append(sid)

    groups = []
    for ids in clusters.values():
        emails = {rows[i].email for i in ids}
        if len(emails) < 2:
            continue
        # matched[sid] = what this application shares with an application under another email
        matched: dict[int, set[str]] = defaultdict(set)

        def mark(kind: str, value_of) -> None:
            seen: dict[object, list[int]] = defaultdict(list)
            for i in ids:
                v = value_of(rows[i])
                if v:
                    seen[v].append(i)
            for same in seen.values():
                if len({rows[i].email for i in same}) >= 2:
                    for i in same:
                        matched[i].add(kind)

        mark("phone", lambda k: k.phone)
        mark("linkedin", lambda k: k.linkedin)
        mark("name", lambda k: k.name)
        mark("name_college", lambda k: (k.name, k.college) if k.name and k.college else None)
        for kinds in matched.values():
            if "name_college" in kinds:
                kinds.discard("name")  # same name + college says it all
        found = set().union(*matched.values()) if matched else set()
        groups.append({
            "ids": sorted(ids),
            "reasons": [r for r in REASONS if r in found],
            "emails": len(emails),
            "matched": {i: [r for r in REASONS if r in matched.get(i, ())] for i in ids},
        })
    # Newest attempt first: ids grow with time, so the group with the latest application leads.
    groups.sort(key=lambda g: g["ids"][-1], reverse=True)
    return groups


class _Index:
    def __init__(self) -> None:
        self.reset()
        self._lock = asyncio.Lock()

    def reset(self) -> None:
        self.rows: dict[int, Keys] = {}
        self.max_id = 0
        self.built_at = 0.0
        self.checked_at = 0.0
        self.groups: list[dict] | None = None
        # Students deleted or marked as test while the server runs. A scan that started before the
        # delete must not bring them back (ids are AUTOINCREMENT, never reused, so this is safe).
        self.forgotten: set[int] = set()

    def _add(self, rows: list[dict]) -> None:
        for r in rows:
            # Test accounts still move max_id on, so they are never read twice.
            self.max_id = max(self.max_id, r["id"])
            if not r.get("is_test") and r["id"] not in self.forgotten:
                self.rows[r["id"]] = keys_of(r)
        if rows:
            self.groups = None

    async def refresh(self, force: bool = False) -> None:
        async with self._lock:
            now = time.monotonic()
            if force or not self.built_at or now - self.built_at > FULL_RESCAN_SECONDS:
                rows = await db.fetch_all(f"SELECT {_COLS} FROM students")
                self.rows, self.max_id, self.groups = {}, 0, None
                self._add(rows)
                self.built_at = self.checked_at = now
            elif now - self.checked_at > NEW_ROWS_CHECK_SECONDS:
                rows = await db.fetch_all(
                    f"SELECT {_COLS} FROM students WHERE id > ? ORDER BY id",
                    (self.max_id,),
                )
                self._add(rows)
                self.checked_at = now

    async def get_groups(self, force: bool = False) -> list[dict]:
        await self.refresh(force)
        if self.groups is None:
            self.groups = build_groups(self.rows)
        return self.groups

    def forget(self, student_id: int) -> None:
        self.forgotten.add(student_id)
        if self.rows.pop(student_id, None) is not None:
            self.groups = None

    def invalidate(self, student_id: int | None = None) -> None:
        """Rescan on next use (e.g. an account was marked real again: match it again)."""
        if student_id is not None:
            self.forgotten.discard(student_id)
        self.built_at = 0.0


_index = _Index()


async def get_groups(force: bool = False) -> list[dict]:
    return await _index.get_groups(force)


async def flagged_ids(force: bool = False) -> dict[int, int]:
    """student_id -> index of its group in get_groups()."""
    return {sid: gi for gi, g in enumerate(await get_groups(force)) for sid in g["ids"]}


def forget(student_id: int) -> None:
    """Call after deleting a student (or marking them as test) so they leave groups immediately."""
    _index.forget(student_id)


def invalidate(student_id: int | None = None) -> None:
    """Force a full rescan on next use. Rare: costs one read per student."""
    _index.invalidate(student_id)


def reset() -> None:
    """Drop everything (tests)."""
    _index.reset()
