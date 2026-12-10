from fastapi import APIRouter, Depends, HTTPException
from db.database import db
from middleware.student_auth import assert_owns, require_student
from services.project_curriculum import get_project_track_for_student, resolve_domain_key
from services.showcase import showcase_for, hashtags_for
from services.enrollment_service import enrollment_service

router = APIRouter(prefix="/api/tasks", tags=["Tasks"])

# Every student LinkedIn caption links to its track's public internship page, so each post sends readers
# (and search interest) to the page that ranks for that track. Hardcoded (not settings.frontend_url)
# because captions are always published publicly, even when the backend runs locally.
SITE_URL = "https://www.skill-me-intern.in"

# curriculum key -> (internship page slug, the search phrase that page targets). Slugs must match
# TRACKS in tools/build_internship_pages.py; tests/edge_cases/test_curriculum.py checks every page exists.
TRACK_PAGES = {
    "web-dev": ("full-stack-web-development", "web development internship"),
    "python": ("python", "Python internship"),
    "react": ("react-frontend", "React internship"),
    "node": ("nodejs-backend", "Node.js internship"),
    "ai-engineer": ("ai-engineer", "AI engineer internship"),
    "genai": ("generative-ai", "generative AI internship"),
    "ml": ("machine-learning", "machine learning internship"),
    "data-science": ("data-science", "data science internship"),
    "sde": ("software-engineering", "SDE internship"),
    "java": ("java-spring-boot", "Spring Boot internship"),
    "cpp": ("cpp-dsa", "DSA internship"),
    "devops": ("devops", "DevOps internship"),
    "cloud": ("cloud-aws", "AWS internship"),
    "flutter": ("flutter-app-development", "Flutter internship"),
    "cyber": ("cybersecurity", "cybersecurity internship"),
    "sql": ("sql-databases", "SQL internship"),
    "uiux": ("ui-ux-design", "UI/UX design internship"),
    "ai-pm": ("ai-product-management", "AI product management internship"),
    "fde": ("forward-deployed-engineer", "forward deployed engineer internship"),
    "qa": ("software-testing-qa", "QA internship"),
}


def _track_phrase(domain_key: str | None) -> str:
    """The search phrase for a track ('AWS internship'). Captions open with it so the post shows up
    when people search LinkedIn or Google for that internship."""
    return TRACK_PAGES.get(domain_key or "", (None, "tech internship"))[1]


def _caption_apply_line(week: int, domain_key: str | None) -> str:
    """'Apply' line for a caption: the track page (or the hub) with UTM tags so analytics can
    attribute applicants to student posts."""
    slug, phrase = TRACK_PAGES.get(domain_key or "", (None, None))
    page = f"{SITE_URL}/internships/{slug}" if slug else f"{SITE_URL}/internships"
    link = f"{page}?utm_source=linkedin&utm_medium=student_post&utm_campaign=week{week}"
    if domain_key:
        link += f"&utm_content={domain_key}"
    what = f"the remote {phrase}" if phrase else "a remote tech internship"
    return f"We're hiring tech interns. Apply for {what} at SkillMe: {link}"


async def _load_student_enrollment(student_id: int, batch_id: int | None) -> tuple[dict, dict]:
    """Student + their enrollment row (`batch_id` is validated against the student)."""
    student = await db.fetch_one("SELECT * FROM students WHERE id = ?", (student_id,))
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    resolved = await enrollment_service.resolve_batch_id(student_id, batch_id)
    enrollment = await db.fetch_one("SELECT * FROM batches WHERE id = ?", (resolved,)) if resolved else None
    if not enrollment:
        raise HTTPException(status_code=404, detail="Student is not enrolled yet")
    return student, enrollment


@router.get("/current/{student_id}/{batch_id}")
async def get_current_tasks(student_id: int, batch_id: int, me: dict = Depends(require_student)):
    # Signed-in students only, and only their own applications: this answer includes the
    # student's name, so without the check anyone could read names by trying ids (fixed 11 Dec).
    await assert_owns(me, student_id)
    student, batch = await _load_student_enrollment(student_id, batch_id)

    prog = await db.fetch_one(
        "SELECT week FROM progress WHERE student_id = ? AND batch_id = ? ORDER BY week DESC LIMIT 1",
        (student_id, batch["id"])
    )
    current_week = int(prog["week"]) if prog else 1

    project_track = get_project_track_for_student(batch["domain"], student_id)
    
    # Generate correlated 4-week post templates, worded for how this domain shows its work
    domain_key = resolve_domain_key(batch["domain"])
    showcase = showcase_for(domain_key)
    proj_name = project_track["project_name"]
    hashtags = hashtags_for(domain_key)

    linkedin_templates = {}
    weeks_dict = project_track.get("weeks", {})
    for w in [1, 2, 3, 4]:
        w_data = weeks_dict.get(str(w), weeks_dict.get(w, {}))
        bullets = "\n".join([f"• {pt}" for pt in w_data.get("post_highlights", [])])

        linkedin_templates[w] = (
            f"🚀 Week {w} of my remote {_track_phrase(domain_key)} at @SkillMe is done! Here's my milestone for '{proj_name}'.\n\n"
            f"{showcase['caption_did'].format(week=w)}\n"
            f"{bullets}\n\n"
            f"{showcase['caption_demo']}\n\n"
            f"{_caption_apply_line(w, domain_key)}\n\n"
            f"{hashtags}"
        )

    # Return ALL 4 weeks of tasks unified in one document
    tasks_list = []
    for w in [1, 2, 3, 4]:
        w_data = weeks_dict.get(str(w), weeks_dict.get(w, {}))
        tasks_list.append({
            "id": f"proj-{student_id}-w{w}",
            "title": w_data.get("title", f"Week {w} Project Task"),
            "description": w_data.get("description", ""),
            "deliverables": w_data.get("deliverables", []),
            "post_highlights": w_data.get("post_highlights", []),
            "week_number": w,
            "difficulty": w_data.get("difficulty") or {1: "Beginner", 2: "Beginner+", 3: "Intermediate"}.get(w, "Intermediate+"),
            "est_hours": w_data.get("est_hours"),
            "is_current": (w == current_week)
        })

    return {
        "student": {"first_name": student["first_name"], "last_name": student["last_name"]},
        "enrollment": {"domain": batch["domain"], "batch_id": batch["id"]},
        "batch": {"domain": batch["domain"]},  # legacy key for frontends deployed before the rename
        "project": {
            "name": project_track["project_name"],
            "tagline": project_track["tagline"],
            "weeks": project_track["weeks"]
        },
        "current_week": current_week,
        "tasks": tasks_list,
        "linkedin_templates": linkedin_templates
    }
