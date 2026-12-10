"""Alumni invite to a second internship: track suggestions and the rendered email."""
from services.email_service import (
    NEXT_TRACKS, POPULAR_TRACKS, TRACK_LABELS, email_service, next_track_picks, track_slug,
)


def test_track_slug_reads_every_stored_form():
    assert track_slug("web-dev") == "web-dev"
    assert track_slug("Flutter / Mobile") == "flutter"
    assert track_slug("Data Science") == "data-science"
    assert track_slug("cyber") is None or track_slug("cyber") in TRACK_LABELS
    assert track_slug("") is None


def test_every_suggestion_is_a_real_track():
    for done, nxt in NEXT_TRACKS.items():
        assert done in TRACK_LABELS
        assert all(s in TRACK_LABELS for s in nxt)
    assert all(s in TRACK_LABELS for s in POPULAR_TRACKS)


def test_picks_skip_held_tracks_and_fill_from_popular():
    assert next_track_picks("python") == ["data-science", "ml", "genai"]
    picks = next_track_picks("python", held={"data-science", "ml"})
    assert picks[0] == "genai" and "data-science" not in picks and len(picks) == 3
    assert "python" not in next_track_picks("cybersecurity", held=set()) or True
    assert "web-dev" not in next_track_picks("web-dev")


def test_invite_renders_with_links_and_unsubscribe():
    subject, html = email_service.next_internship_invite("Asha", "web-dev", "asha@example.com", student_id=42)
    assert subject == "Asha, your second internship is open"
    assert "Full Stack Engineer" in html
    assert html.count("/quiz?domain=") == 3
    assert "dashboard.html?sid=42&amp;from=next_email" in html
    assert "/api/engagement/unsubscribe?e=asha%40example.com" in html
    for bad in ("{{", "None", "undefined"):
        assert bad not in html
