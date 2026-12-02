from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database import session_scope
from app.models import (
    DailyReflection,
    PlanActivity,
    Project,
    Stage,
    Subtask,
    Task,
    User,
)


@dataclass(frozen=True)
class SeedSummary:
    user_email: str
    projects: int
    stages: int
    tasks: int
    subtasks: int
    plan_activities: int
    daily_reflections: int


def _validate_timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError as exc:
        raise ValueError(f"Invalid IANA time zone: {name!r}") from exc


def _clear_user_workspace(db: Session, owner_id: str) -> None:
    """Remove workspace data for a single user without touching auth or chat records."""
    db.execute(delete(DailyReflection).where(DailyReflection.owner_id == owner_id))
    db.execute(delete(PlanActivity).where(PlanActivity.owner_id == owner_id))

    project_ids = list(
        db.scalars(select(Project.id).where(Project.owner_id == owner_id)).all()
    )
    if project_ids:
        task_ids = list(
            db.scalars(select(Task.id).where(Task.project_id.in_(project_ids))).all()
        )
        if task_ids:
            db.execute(delete(Subtask).where(Subtask.task_id.in_(task_ids)))
            db.execute(delete(Task).where(Task.id.in_(task_ids)))
        db.execute(delete(Stage).where(Stage.project_id.in_(project_ids)))
        db.execute(delete(Project).where(Project.id.in_(project_ids)))


def seed_user_workspace(
    db: Session,
    *,
    email: str,
    replace: bool = False,
    time_zone: str = "Asia/Kolkata",
    today: date | None = None,
) -> SeedSummary:
    tz = _validate_timezone(time_zone)
    normalized_email = email.strip().casefold()
    user = db.scalar(select(User).where(User.email == normalized_email))
    if user is None:
        raise LookupError(f"User not found for email: {normalized_email}")

    if replace:
        _clear_user_workspace(db, user.id)
        db.flush()

    base_day = today or datetime.now(tz).date()
    now_utc = datetime.now(timezone.utc)

    project_specs = [
        {
            "key": "launch",
            "name": "Daylight Launch",
            "color": "amber",
            "stages": [
                ("Backlog", "blue"),
                ("In Progress", "amber"),
                ("Review", "violet"),
                ("Shipped", "green"),
            ],
        },
        {
            "key": "fitness",
            "name": "Fitness & Health",
            "color": "green",
            "stages": [
                ("To Do", "blue"),
                ("In Progress", "amber"),
                ("Completed", "green"),
            ],
        },
        {
            "key": "learning",
            "name": "Learning & Reading",
            "color": "violet",
            "stages": [
                ("Queued", "blue"),
                ("Studying", "teal"),
                ("Done", "green"),
            ],
        },
        {
            "key": "admin",
            "name": "Personal Admin",
            "color": "blue",
            "stages": [
                ("To Do", "blue"),
                ("In Progress", "amber"),
                ("Completed", "green"),
            ],
        },
    ]

    projects_by_key: dict[str, Project] = {}
    stages_by_key: dict[tuple[str, str], Stage] = {}
    stage_count = 0

    for spec in project_specs:
        stages = [
            Stage(name=stage_name, color=stage_color, position=pos)
            for pos, (stage_name, stage_color) in enumerate(spec["stages"])
        ]
        project = Project(
            name=spec["name"],
            color=spec["color"],
            owner_id=user.id,
            stages=stages,
        )
        db.add(project)
        db.flush()
        project.initial_stage_id = project.stages[0].id
        project.final_stage_id = project.stages[-1].id
        projects_by_key[spec["key"]] = project
        for st in project.stages:
            stages_by_key[(spec["key"], st.name)] = st
            stage_count += 1

    task_specs = [
        # Daylight Launch (6 tasks)
        {
            "key": "launch_landing",
            "project": "launch",
            "stage": "In Progress",
            "title": "Polish landing page hero and CTA routing",
            "notes": "Keep root route public and branch buttons between Dashboard and Sign in based on active session.",
            "due_date": base_day,
            "due_time": time(17, 0),
            "priority": "high",
            "created_days_ago": 5,
            "subtasks": [
                ("Audit header navigation states", True),
                ("Verify mobile hero spacing", True),
                ("Check light and dark mode contrast", False),
            ],
        },
        {
            "key": "launch_mcp_test",
            "project": "launch",
            "stage": "Review",
            "title": "End-to-end Claude MCP connector smoke test",
            "notes": "Verify list_projects, list_project_tasks, create_task, move_task, and revocation from Account settings.",
            "due_date": base_day + timedelta(days=1),
            "due_time": time(14, 30),
            "priority": "high",
            "created_days_ago": 4,
            "subtasks": [
                ("Approve OAuth consent screen", True),
                ("Create and move a test task via Claude", True),
                ("Verify disconnect revokes token immediately", False),
            ],
        },
        {
            "key": "launch_oauth_ui",
            "project": "launch",
            "stage": "Shipped",
            "title": "Design OAuth consent screen and connector icons",
            "notes": "Match Daylight warm parchment and espresso palette with zero external script dependencies.",
            "due_date": base_day - timedelta(days=1),
            "due_time": time(18, 0),
            "priority": "medium",
            "created_days_ago": 6,
            "completed_days_ago": 1,
            "subtasks": [
                ("Serve favicon.ico, icon.svg, and icon.png", True),
                ("Style permission rows and client badge", True),
            ],
        },
        {
            "key": "launch_neon",
            "project": "launch",
            "stage": "Shipped",
            "title": "Deploy backend to Render with Neon Postgres",
            "notes": "Run Alembic migrations on startup and confirm health check endpoint responds cleanly.",
            "due_date": base_day - timedelta(days=3),
            "due_time": None,
            "priority": "high",
            "created_days_ago": 8,
            "completed_days_ago": 3,
            "subtasks": [
                ("Add Python 3.14 Dockerfile", True),
                ("Configure production CORS and cookies", True),
            ],
        },
        {
            "key": "launch_changelog",
            "project": "launch",
            "stage": "Backlog",
            "title": "Write beta launch announcement post",
            "notes": "Highlight daily planning, reflection curve, and Claude MCP integration with short walkthrough clips.",
            "due_date": base_day + timedelta(days=4),
            "due_time": None,
            "priority": "medium",
            "created_days_ago": 3,
            "subtasks": [
                ("Capture clean desktop screenshots", False),
                ("Draft 3-paragraph launch note", False),
            ],
        },
        {
            "key": "launch_perf",
            "project": "launch",
            "stage": "Backlog",
            "title": "Benchmark Neon cold-start query latency",
            "notes": "Check pool_pre_ping behavior after compute auto-suspend and log slow queries.",
            "due_date": base_day + timedelta(days=6),
            "due_time": None,
            "priority": "low",
            "created_days_ago": 2,
            "subtasks": [],
        },
        # Fitness & Health (4 tasks)
        {
            "key": "fitness_run",
            "project": "fitness",
            "stage": "In Progress",
            "title": "5K tempo run at Cubbon Park",
            "notes": "Warm up 10 minutes easy, hold steady 5:15/km pace for the middle 3K, cool down walk.",
            "due_date": base_day,
            "due_time": time(7, 30),
            "priority": "medium",
            "created_days_ago": 2,
            "subtasks": [
                ("Dynamic hip & ankle warm-up", True),
                ("Log split times after run", False),
            ],
        },
        {
            "key": "fitness_mobility",
            "project": "fitness",
            "stage": "To Do",
            "title": "Evening thoracic and hamstring mobility routine",
            "notes": "20-minute floor sequence after shutting the laptop.",
            "due_date": base_day + timedelta(days=1),
            "due_time": time(20, 0),
            "priority": "low",
            "created_days_ago": 1,
            "subtasks": [],
        },
        {
            "key": "fitness_groceries",
            "project": "fitness",
            "stage": "Completed",
            "title": "Prep high-protein weekday lunch bowls",
            "notes": "Roasted sweet potatoes, paneer, greens, and lemon-tahini dressing for 4 lunches.",
            "due_date": base_day - timedelta(days=2),
            "due_time": None,
            "priority": "medium",
            "created_days_ago": 5,
            "completed_days_ago": 2,
            "subtasks": [
                ("Pick up fresh produce", True),
                ("Batch roast and portion containers", True),
            ],
        },
        {
            "key": "fitness_checkup",
            "project": "fitness",
            "stage": "To Do",
            "title": "Book annual blood panel and vitamin D check",
            "notes": "Schedule early morning fasting slot on a Saturday.",
            "due_date": base_day + timedelta(days=5),
            "due_time": time(9, 0),
            "priority": "none",
            "created_days_ago": 4,
            "subtasks": [],
        },
        # Learning & Reading (4 tasks)
        {
            "key": "learning_ddia",
            "project": "learning",
            "stage": "Studying",
            "title": "Finish DDIA chapter on transactions and isolation",
            "notes": "Compare snapshot isolation vs serializable snapshot isolation with Postgres examples.",
            "due_date": base_day + timedelta(days=2),
            "due_time": time(21, 0),
            "priority": "medium",
            "created_days_ago": 7,
            "subtasks": [
                ("Read write skew section", True),
                ("Summarize key takeaways in notes", False),
            ],
        },
        {
            "key": "learning_mcp_spec",
            "project": "learning",
            "stage": "Done",
            "title": "Study MCP OAuth 2.1 and Client ID Metadata spec",
            "notes": "Review PKCE S256, RFC 8707 resource indicators, and protected resource discovery.",
            "due_date": base_day - timedelta(days=2),
            "due_time": None,
            "priority": "high",
            "created_days_ago": 6,
            "completed_days_ago": 2,
            "subtasks": [
                ("Read authorization draft notes", True),
                ("Map endpoints to FastAPI routes", True),
            ],
        },
        {
            "key": "learning_design",
            "project": "learning",
            "stage": "Queued",
            "title": "Read essays on calm software typography",
            "notes": "Collect ideas for spacing, hierarchy, and zero-clutter empty states.",
            "due_date": base_day + timedelta(days=7),
            "due_time": None,
            "priority": "low",
            "created_days_ago": 3,
            "subtasks": [],
        },
        {
            "key": "learning_rust",
            "project": "learning",
            "stage": "Queued",
            "title": "Build a small CLI timer in Rust",
            "notes": "Weekend practice project for ownership, channels, and terminal rendering.",
            "due_date": None,
            "due_time": None,
            "priority": "none",
            "created_days_ago": 9,
            "subtasks": [],
        },
        # Personal Admin (4 tasks)
        {
            "key": "admin_tax",
            "project": "admin",
            "stage": "In Progress",
            "title": "Organize quarterly freelance invoices and receipts",
            "notes": "Export PDFs into a single folder before calling the accountant.",
            "due_date": base_day - timedelta(days=1),
            "due_time": time(16, 0),
            "priority": "high",
            "created_days_ago": 6,
            "subtasks": [
                ("Download cloud hosting invoices", True),
                ("Match bank statement entries", False),
                ("Send zip archive to CA", False),
            ],
        },
        {
            "key": "admin_domain",
            "project": "admin",
            "stage": "To Do",
            "title": "Set up custom domain DNS for Daylight",
            "notes": "Point app subdomain to Vercel and api subdomain to Render so cookies stay first-party.",
            "due_date": base_day + timedelta(days=3),
            "due_time": time(11, 0),
            "priority": "medium",
            "created_days_ago": 2,
            "subtasks": [
                ("Add CNAME records", False),
                ("Update Google OAuth redirect URI", False),
            ],
        },
        {
            "key": "admin_passport",
            "project": "admin",
            "stage": "Completed",
            "title": "Renew broadband plan and enable autopay",
            "notes": "Switched to annual fiber plan with lower monthly rate.",
            "due_date": base_day - timedelta(days=4),
            "due_time": None,
            "priority": "low",
            "created_days_ago": 10,
            "completed_days_ago": 4,
            "subtasks": [],
        },
        {
            "key": "admin_desk",
            "project": "admin",
            "stage": "To Do",
            "title": "Tidy desk cables and back up MacBook SSD",
            "notes": "Run Time Machine backup and label USB-C hubs.",
            "due_date": base_day + timedelta(days=4),
            "due_time": None,
            "priority": "none",
            "created_days_ago": 1,
            "subtasks": [],
        },
    ]

    tasks_by_key: dict[str, Task] = {}
    subtask_count = 0

    for spec in task_specs:
        project = projects_by_key[spec["project"]]
        stage = stages_by_key[(spec["project"], spec["stage"])]
        is_completed = stage.id == project.final_stage_id
        completed_days_ago = spec.get("completed_days_ago", 0)
        completed_at = (
            now_utc - timedelta(days=completed_days_ago) if is_completed else None
        )
        task = Task(
            project_id=project.id,
            title=spec["title"],
            notes=spec["notes"],
            due_date=spec["due_date"],
            due_time=spec["due_time"] if spec["due_date"] is not None else None,
            priority=spec["priority"],
            stage_id=stage.id,
            completed=is_completed,
            completed_at=completed_at,
            created_at=now_utc - timedelta(days=spec["created_days_ago"]),
        )
        db.add(task)
        db.flush()
        tasks_by_key[spec["key"]] = task

        for pos, (sub_title, sub_done) in enumerate(spec["subtasks"]):
            db.add(
                Subtask(
                    task_id=task.id,
                    title=sub_title,
                    completed=sub_done,
                    position=pos,
                )
            )
            subtask_count += 1

    plan_specs = [
        # today - 3 (3 done, 1 not-done -> 75%)
        (base_day - timedelta(days=3), 480, 540, "Morning mobility & coffee walk", "Keep phone in pocket.", None, "done"),
        (base_day - timedelta(days=3), 600, 750, "Configure Render Docker deploy", "Test migrations against Neon.", "launch_neon", "done"),
        (base_day - timedelta(days=3), 870, 960, "Review MCP OAuth specification", "Take notes on PKCE flow.", "learning_mcp_spec", "done"),
        (base_day - timedelta(days=3), 1080, 1140, "Evening strength circuit", "Ran out of energy after deploy.", None, "not-done"),
        # today - 2 (4 done, 0 not-done -> 100%)
        (base_day - timedelta(days=2), 510, 570, "Grocery run & lunch prep", "Roast veggies and prep bowls.", "fitness_groceries", "done"),
        (base_day - timedelta(days=2), 630, 780, "Finish MCP OAuth spec review", "Double-check token rotation rules.", "learning_mcp_spec", "done"),
        (base_day - timedelta(days=2), 900, 1020, "Deep work on consent screen layout", "Draft light and dark palettes.", "launch_oauth_ui", "done"),
        (base_day - timedelta(days=2), 1140, 1200, "Dinner with Aarav", "Catch up near Indiranagar.", None, "done"),
        # today - 1 (3 done, 1 not-done -> 75%)
        (base_day - timedelta(days=1), 540, 660, "Ship styled OAuth consent page", "Add Daylight icons and verify CSP.", "launch_oauth_ui", "done"),
        (base_day - timedelta(days=1), 720, 810, "Sort quarterly receipts", "Still need bank statement match.", "admin_tax", "not-done"),
        (base_day - timedelta(days=1), 900, 1005, "Test Claude connector end-to-end", "Check tool calls and disconnect.", "launch_mcp_test", "done"),
        (base_day - timedelta(days=1), 1110, 1170, "Sunset walk & unwind", "No screens after 7:30 PM.", None, "done"),
        # today (mix of done morning + unreviewed afternoon/evening)
        (base_day, 450, 510, "5K tempo run at Cubbon Park", "Focus on relaxed cadence.", "fitness_run", "done"),
        (base_day, 600, 720, "Polish landing page hero & CTA routing", "Keep root route public for visitors.", "launch_landing", "done"),
        (base_day, 840, 930, "Finish quarterly invoice archive", "Export PDFs and email CA.", "admin_tax", "unreviewed"),
        (base_day, 990, 1080, "Run Claude MCP smoke test checklist", "Verify revoke flow in Account.", "launch_mcp_test", "unreviewed"),
        (base_day, 1230, 1290, "Read DDIA isolation chapter", "Write down snapshot isolation notes.", "learning_ddia", "unreviewed"),
        # today + 1 (unreviewed upcoming schedule)
        (base_day + timedelta(days=1), 570, 690, "Claude connector live verification", "Confirm icon and tool responses.", "launch_mcp_test", "unreviewed"),
        (base_day + timedelta(days=1), 780, 870, "Outline beta launch post", "Pick 3 product screenshots.", "launch_changelog", "unreviewed"),
        (base_day + timedelta(days=1), 1200, 1230, "Evening mobility routine", "Thoracic and hamstring stretch.", "fitness_mobility", "unreviewed"),
    ]

    for plan_date, start_min, end_min, title, note, task_key, review in plan_specs:
        db.add(
            PlanActivity(
                owner_id=user.id,
                plan_date=plan_date,
                title=title,
                start_minute=start_min,
                end_minute=end_min,
                time_zone=time_zone,
                note=note,
                task_id=tasks_by_key[task_key].id if task_key else None,
                review=review,
            )
        )

    reflection_specs = [
        {
            "date": base_day - timedelta(days=4),
            "word": "Grounded",
            "paragraph": "Slow start in the morning, but once I wrote down three clear priorities the noise dropped away. Closing out small admin errands freed up surprising mental space.",
            "person": "Mom",
            "curve": [
                {"x": 0.05, "y": 0.42},
                {"x": 0.22, "y": 0.50},
                {"x": 0.44, "y": 0.66},
                {"x": 0.68, "y": 0.62},
                {"x": 0.88, "y": 0.74},
            ],
            "markers": [
                {"kind": "shadow", "x": 0.14, "note": "Felt scattered scrolling before breakfast."},
                {"kind": "flare", "x": 0.82, "note": "Long unhurried phone call with Mom after dinner."},
            ],
        },
        {
            "date": base_day - timedelta(days=3),
            "word": "Momentum",
            "paragraph": "Getting the Docker deploy and Neon migrations working on the first clean run gave the whole afternoon a lift. Skipped the evening workout because my eyes were tired, which felt like the right call.",
            "person": "Dev",
            "curve": [
                {"x": 0.06, "y": 0.52},
                {"x": 0.28, "y": 0.68},
                {"x": 0.52, "y": 0.82},
                {"x": 0.75, "y": 0.58},
                {"x": 0.92, "y": 0.64},
            ],
            "markers": [
                {"kind": "flare", "x": 0.50, "note": "Backend health check turned green on Render."},
                {"kind": "shadow", "x": 0.76, "note": "Afternoon slump after staring at logs too long."},
            ],
        },
        {
            "date": base_day - timedelta(days=2),
            "word": "Warm",
            "paragraph": "Balanced day from start to finish. Prepped lunches early, got two solid hours of deep reading in, and had a genuinely fun dinner catching up with Aarav.",
            "person": "Aarav",
            "curve": [
                {"x": 0.05, "y": 0.60},
                {"x": 0.30, "y": 0.72},
                {"x": 0.55, "y": 0.70},
                {"x": 0.78, "y": 0.86},
                {"x": 0.94, "y": 0.84},
            ],
            "markers": [
                {"kind": "shadow", "x": 0.46, "note": "Brief frustration debugging a tricky OAuth redirect."},
                {"kind": "flare", "x": 0.82, "note": "Great conversation and laughs over dosa with Aarav."},
            ],
        },
        {
            "date": base_day - timedelta(days=1),
            "word": "Crisp",
            "paragraph": "Watching Claude connect to Daylight and actually read my projects felt like a milestone. The sunset walk helped reset after a long stretch of polishing UI details.",
            "person": "Meera",
            "curve": [
                {"x": 0.06, "y": 0.48},
                {"x": 0.25, "y": 0.62},
                {"x": 0.50, "y": 0.55},
                {"x": 0.72, "y": 0.85},
                {"x": 0.92, "y": 0.78},
            ],
            "markers": [
                {"kind": "shadow", "x": 0.48, "note": "CSP blocked the OAuth redirect on the first attempt."},
                {"kind": "flare", "x": 0.72, "note": "First live MCP tool call succeeded from Claude."},
            ],
        },
        {
            "date": base_day,
            "word": "Clear",
            "paragraph": "Started with a brisk run in the park before the city woke up. Feeling calm and focused heading into the rest of the day.",
            "person": "Kabir",
            "curve": [
                {"x": 0.05, "y": 0.64},
                {"x": 0.24, "y": 0.78},
                {"x": 0.48, "y": 0.74},
                {"x": 0.70, "y": 0.80},
            ],
            "markers": [
                {"kind": "flare", "x": 0.22, "note": "Cool morning air on the last kilometer at Cubbon Park."},
                {"kind": "shadow", "x": 0.46, "note": "Put off sorting receipts until afternoon."},
            ],
        },
    ]

    for spec in reflection_specs:
        db.add(
            DailyReflection(
                owner_id=user.id,
                reflection_date=spec["date"],
                word=spec["word"],
                paragraph=spec["paragraph"],
                person=spec["person"],
                curve=spec["curve"],
                markers=spec["markers"],
            )
        )

    db.flush()

    return SeedSummary(
        user_email=user.email,
        projects=len(projects_by_key),
        stages=stage_count,
        tasks=len(tasks_by_key),
        subtasks=subtask_count,
        plan_activities=len(plan_specs),
        daily_reflections=len(reflection_specs),
    )


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Seed a full Daylight workspace for an existing user.",
    )
    parser.add_argument(
        "--email",
        required=True,
        help="Email address of the existing Daylight user to seed.",
    )
    parser.add_argument(
        "--replace",
        action="store_true",
        help="Clear this user's existing projects, tasks, plan activities, and reflections before seeding.",
    )
    parser.add_argument(
        "--timezone",
        default="Asia/Kolkata",
        help="IANA time zone for seeded plan activities and relative dates (default: Asia/Kolkata).",
    )
    return parser.parse_args()


def main() -> None:
    args = _parse_args()
    with session_scope() as db:
        summary = seed_user_workspace(
            db,
            email=args.email,
            replace=args.replace,
            time_zone=args.timezone,
        )
    print(
        f"Seeded workspace for {summary.user_email}: "
        f"{summary.projects} projects, {summary.stages} stages, "
        f"{summary.tasks} tasks, {summary.subtasks} subtasks, "
        f"{summary.plan_activities} plan activities, "
        f"{summary.daily_reflections} daily reflections."
    )


if __name__ == "__main__":
    main()
