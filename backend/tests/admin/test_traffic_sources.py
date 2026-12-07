"""
Traffic sources tab: raw referrers / UTM values are cleaned into one source name and channel,
and the /analytics/sources endpoints count applicants by first touch.
The classifier cases are real values seen in production on 7 Dec 2026.
"""
import pytest

from services.source_classifier import classify, classify_student, landing_path, referrer_label


@pytest.mark.parametrize("raw, expected", [
    ("android-app://com.google.android.gm/", ("Gmail", "Email")),          # was filed as "google"
    ("android-app://com.google.android.googlequicksearchbox/", ("Google", "Search")),
    ("https://www.google.com/", ("Google", "Search")),
    ("https://gemini.google.com/", ("Gemini", "AI assistants")),            # was filed as "google"
    ("chatgpt.com", ("ChatGPT", "AI assistants")),
    ("com.linkedin.android", ("LinkedIn", "Social")),                       # was a separate source
    ("http://lnkd.in/", ("LinkedIn", "Social")),
    ("api.unstop.com", ("Unstop", "Job & career sites")),
    ("in.search.yahoo.com", ("Yahoo", "Search")),
    ("search.brave.com", ("Brave Search", "Search")),
    ("l.threads.com", ("Threads", "Social")),
    ("l.meta.ai", ("Meta AI", "AI assistants")),
    ("noai.duckduckgo.com", ("DuckDuckGo", "Search")),
    ("internationalstudentsguide.org", ("internationalstudentsguide.org", "Other websites")),
    ("Direct / None", ("Direct", "Direct")),                                # DataFast label
    ("Google", ("Google", "Search")),                                       # DataFast label
    ("", ("Direct", "Direct")),
])
def test_classify_real_values(raw, expected):
    assert classify(raw) == expected


def test_medium_overrides_channel():
    assert classify("newsletter-tool", "email") == ("newsletter-tool", "Email")
    assert classify("google", "cpc") == ("Google", "Paid ads")


def test_student_referrer_beats_derived_name_but_not_utm():
    gmail = {"attribution_captured": 1, "first_touch_source": "google", "utm_source": None,
             "referrer": "android-app://com.google.android.gm/"}
    assert classify_student(gmail) == ("Gmail", "Email")
    # first touch came from utm_source=chatgpt.com: the tag wins over the referrer
    tagged = {"attribution_captured": 1, "first_touch_source": "chatgpt.com", "utm_source": "chatgpt.com",
              "referrer": "https://www.google.com/"}
    assert classify_student(tagged) == ("ChatGPT", "AI assistants")
    assert classify_student({"attribution_captured": 0}) == ("Before tracking", "Before tracking")


def test_landing_and_referrer_labels():
    assert landing_path("/internships/python?utm_source=chatgpt.com") == "/internships/python"
    assert landing_path("/internships/") == "/internships"
    assert landing_path("/quiz.html") == "/quiz"
    assert landing_path(None) == "(unknown)"
    assert referrer_label("android-app://com.linkedin.android/") == "com.linkedin.android (Android app)"
    assert referrer_label("https://www.linkedin.com/feed/foryou/?x=1") == "linkedin.com/feed/foryou"


BASE = {"referral_source": "LinkedIn", "first_name": "Asha", "last_name": "Rao", "domain": "python"}


async def _apply(client, email, attribution=None):
    body = {**BASE, "email": email}
    if attribution is not None:
        body["attribution"] = attribution
    r = await client.post("/api/students/apply", json=body)
    assert r.status_code == 200, r.text


@pytest.mark.admin
class TestSourcesEndpoint:
    async def test_counts_by_channel_and_source(self, client, admin_headers):
        await _apply(client, "g@x.com", {"first_touch_source": "google", "referrer": "android-app://com.google.android.gm/",
                                         "landing_page": "/apply?view=status", "first_touch_at": "2026-11-01T10:00:00.000Z"})
        await _apply(client, "l1@x.com", {"first_touch_source": "linkedin", "referrer": "https://www.linkedin.com/",
                                          "landing_page": "/internships/python?utm_source=linkedin"})
        await _apply(client, "l2@x.com", {"first_touch_source": "com.linkedin.android",
                                          "referrer": "android-app://com.linkedin.android/"})
        await _apply(client, "c@x.com", {"first_touch_source": "chatgpt.com", "utm_source": "chatgpt.com",
                                         "last_touch_source": "google"})
        await _apply(client, "d@x.com", {"first_touch_source": "direct"})
        await _apply(client, "old@x.com")  # no attribution = before tracking

        r = await client.get("/api/admin/analytics/sources?fresh=true", headers=admin_headers)
        assert r.status_code == 200, r.text
        d = r.json()
        ch = {c["channel"]: c["applications"] for c in d["channels"]}
        assert ch == {"Email": 1, "Social": 2, "AI assistants": 1, "Direct": 1, "Before tracking": 1}
        src = {s["source"]: s["applications"] for s in d["sources"]}
        assert src["LinkedIn"] == 2 and src["Gmail"] == 1 and src["ChatGPT"] == 1
        assert d["summary"]["applications"] == 6 and d["summary"]["tracked"] == 5
        assert d["summary"]["top_source"]["name"] == "LinkedIn"
        assert {p["path"] for p in d["landing_pages"]} >= {"/apply", "/internships/python"}
        # ChatGPT first, Google last: one real switch; the Gmail row has no last touch, so no false switch
        assert d["touches"]["switched"] == 1
        assert d["touches"]["pairs"] == [{"first": "ChatGPT", "last": "Google", "count": 1}]
        assert d["web"] == {"configured": False}
        assert "people" not in d  # the list is paged separately

    async def test_people_filter_and_paging(self, client, admin_headers):
        for i in range(3):
            await _apply(client, f"l{i}@x.com", {"first_touch_source": "linkedin", "referrer": "https://www.linkedin.com/"})
        await _apply(client, "d@x.com", {"first_touch_source": "direct"})
        await client.get("/api/admin/analytics/sources?fresh=true", headers=admin_headers)

        r = (await client.get("/api/admin/analytics/sources/people?source_name=LinkedIn&limit=2", headers=admin_headers)).json()
        assert r["total"] == 3 and r["total_pages"] == 2 and len(r["people"]) == 2
        assert all(p["source"] == "LinkedIn" and p["channel"] == "Social" for p in r["people"])
        r = (await client.get("/api/admin/analytics/sources/people?channel=Direct", headers=admin_headers)).json()
        assert [p["email"] for p in r["people"]] == ["d@x.com"]
        r = (await client.get("/api/admin/analytics/sources/people?q=l1@", headers=admin_headers)).json()
        assert r["total"] == 1

    async def test_people_sort_by_date_and_pages_never_overlap(self, client, admin_headers):
        from tests.conftest import test_db
        for i in range(5):
            await _apply(client, f"p{i}@x.com", {"first_touch_source": "direct"})
        # Two share the exact same second: paging must still not repeat or skip anyone.
        stamps = ["2026-11-01 10:00:00", "2026-11-02 10:00:00", "2026-11-02 10:00:00", "2026-11-03 10:00:00", "2026-11-04 10:00:00"]
        for i, t in enumerate(stamps):
            await test_db.execute("UPDATE students SET created_at = ? WHERE email = ?", (t, f"p{i}@x.com"))
        await client.get("/api/admin/analytics/sources?fresh=true", headers=admin_headers)

        async def walk(sort):
            seen, page = [], 1
            while True:
                r = (await client.get(f"/api/admin/analytics/sources/people?sort={sort}&limit=2&page={page}", headers=admin_headers)).json()
                assert r["sort"] == sort
                seen += [p["email"] for p in r["people"]]
                if page >= r["total_pages"]:
                    return seen
                page += 1

        newest, oldest = await walk("newest"), await walk("oldest")
        assert len(newest) == len(set(newest)) == 5
        assert newest[0] == "p4@x.com" and newest[-1] == "p0@x.com"
        assert oldest == list(reversed(newest))
        r = await client.get("/api/admin/analytics/sources/people?sort=sideways", headers=admin_headers)
        assert r.status_code == 422

    async def test_requires_admin_and_valid_dates(self, client, admin_headers):
        assert (await client.get("/api/admin/analytics/sources")).status_code in (401, 403)
        r = await client.get("/api/admin/analytics/sources?from=2026-12-07&to=2026-12-01", headers=admin_headers)
        assert r.status_code == 400


def test_datafast_visitors_line_up_with_applicants():
    """Visitors from a DataFast report are matched to applicants by the same clean source name."""
    from services.traffic_sources_service import report
    students = [{
        "id": i, "name": "A", "email": f"{i}@x.com", "applied_at": "2026-12-01 10:00:00", "applied_ts": None,
        "is_test": 0, "domain_key": "python", "domain_label": "Python", "country_key": "IN", "country_label": "India",
        "source_key": "google", "campaign_key": "(none)", "source_name": src, "channel": ch,
        "is_enrolled": True, "is_started": False, "is_completed": False, "has_paid": False, "paid_amount": 0,
        "landing_page": "/", "referrer": None, "utm_source": None, "utm_medium": None, "utm_campaign": None,
        "last_touch_source": None, "first_touch_source": None, "first_touch_at": None, "self_reported": "LinkedIn",
        "referral_source": "LinkedIn",
    } for i, (src, ch) in enumerate([("Google", "Search"), ("Google", "Search"), ("Direct", "Direct")])]
    web = {"configured": True, "sections": {
        "overview": {"ok": True, "data": [{"visitors": 200}]},
        "referrers": {"ok": True, "pagination": {"total": 60}, "data": [
            {"referrer": "Google", "visitors": 80}, {"referrer": "google.co.in", "visitors": 20},
            {"referrer": "Direct / None", "visitors": 90}, {"referrer": "reddit.com", "visitors": 10}]},
    }}
    flt = {"date_from": None, "date_to": None, "domain": None, "source": None, "campaign": None,
           "include_test": False, "country": None}
    d = report(students, flt, web)
    by = {s["source"]: s for s in d["sources"]}
    assert by["Google"]["visitors"] == 100 and by["Google"]["visit_to_apply"] == 2.0
    assert by["Direct"]["visitors"] == 90
    assert by["Reddit"]["applications"] == 0 and by["Reddit"]["visitors"] == 10  # visitors but no applicants yet
    assert d["summary"]["visitors"] == 200 and d["summary"]["visit_to_apply"] == 1.5
    assert {c["channel"]: c["visitors"] for c in d["channels"]}["Social"] == 10
    assert d["web"]["ok"] and d["web"]["partial"] is True

    failed = report(students, flt, {"configured": True, "sections": {"referrers": {"ok": False, "error": "429"}}})
    assert failed["summary"]["applications"] == 3 and failed["web"]["error"] == "429"
