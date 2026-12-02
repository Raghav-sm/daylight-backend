from datetime import date, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models import (
    AuthSession,
    DailyReflection,
    PlanActivity,
    Project,
    Stage,
    Subtask,
    Task,
    User,
)
from app.schemas.plan import PlanActivityCreate, PlanLinkInput
from app.schemas.reflection import ReflectionWrite
from app.services.auth_service import _create_session
from scripts.seed_user_data import seed_user_workspace


def test_seed_user_workspace_invariants_and_replace_isolation(db_engine):
    with Session(db_engine) as db:
        target = User(name="Rishi", email="rishi@gmail.com", password_hash=None)
        other = User(name="Other", email="other@example.com", password_hash=None)
        db.add_all([target, other])
        db.flush()

        # Existing session for target user must survive replace=True.
        session_row, _, _ = _create_session(db, target)
        db.flush()
        target_session_id = session_row.id

        # Existing workspace data for other user must stay untouched.
        other_stage = Stage(name="To Do", color="blue", position=0)
        other_project = Project(name="Other Project", color="red", owner_id=other.id, stages=[other_stage])
        db.add(other_project)
        db.flush()
        other_project.initial_stage_id = other_stage.id
        other_project.final_stage_id = other_stage.id
        db.add(Task(project_id=other_project.id, title="Keep me", stage_id=other_stage.id))
        db.add(
            PlanActivity(
                owner_id=other.id,
                plan_date=date(2026, 11, 27),
                title="Other plan",
                start_minute=540,
                end_minute=600,
                time_zone="Asia/Kolkata",
                review="done",
            )
        )
        db.add(
            DailyReflection(
                owner_id=other.id,
                reflection_date=date(2026, 11, 27),
                word="Steady",
                paragraph="Untouched reflection.",
                person="Sam",
                curve=[{"x": 0.1, "y": 0.5}, {"x": 0.9, "y": 0.7}],
                markers=[],
            )
        )
        db.commit()

        first_summary = seed_user_workspace(
            db,
            email="RISHI@gmail.com",
            replace=True,
            time_zone="Asia/Kolkata",
            today=date(2026, 11, 27),
        )
        db.commit()

        assert first_summary.projects == 4
        assert first_summary.tasks == 18
        assert first_summary.plan_activities == 20
        assert first_summary.daily_reflections == 5

        # Re-seeding with replace=True replaces cleanly without duplicating rows.
        second_summary = seed_user_workspace(
            db,
            email="rishi@gmail.com",
            replace=True,
            time_zone="Asia/Kolkata",
            today=date(2026, 11, 27),
        )
        db.commit()
        assert second_summary == first_summary

        # AuthSession for target user is preserved.
        assert db.get(AuthSession, target_session_id) is not None

        # Verify projects, stages, tasks, and subtasks invariants.
        projects = db.scalars(
            select(Project)
            .options(selectinload(Project.stages), selectinload(Project.tasks).selectinload(Task.subtasks))
            .where(Project.owner_id == target.id)
        ).all()
        assert len(projects) == 4
        owned_task_project = {}
        for project in projects:
            assert project.initial_stage_id == project.stages[0].id
            assert project.final_stage_id == project.stages[-1].id
            for task in project.tasks:
                owned_task_project[task.id] = project.id
                is_final = task.stage_id == project.final_stage_id
                assert task.completed is is_final
                assert (task.completed_at is not None) is is_final
                if task.due_time is not None:
                    assert task.due_date is not None

        assert len(owned_task_project) == second_summary.tasks
        assert sum(len(t.subtasks) for p in projects for t in p.tasks) == second_summary.subtasks

        # Verify PlanActivity rows pass schema validation and link only to owned tasks.
        activities = db.scalars(select(PlanActivity).where(PlanActivity.owner_id == target.id)).all()
        assert len(activities) == second_summary.plan_activities
        linked_count = 0
        for act in activities:
            link = None
            if act.task_id is not None:
                linked_count += 1
                assert act.task_id in owned_task_project
                link = PlanLinkInput(project_id=owned_task_project[act.task_id], task_id=act.task_id)
            PlanActivityCreate(
                date=act.plan_date,
                title=act.title,
                start_minute=act.start_minute,
                end_minute=act.end_minute,
                time_zone=act.time_zone,
                note=act.note,
                link=link,
            )
            assert act.review in {"unreviewed", "done", "not-done"}
        assert linked_count > 0

        # Verify DailyReflection rows pass ReflectionWrite validation.
        reflections = db.scalars(select(DailyReflection).where(DailyReflection.owner_id == target.id)).all()
        assert len(reflections) == second_summary.daily_reflections
        for ref in reflections:
            ReflectionWrite(
                word=ref.word,
                paragraph=ref.paragraph,
                person=ref.person,
                curve=ref.curve,
                markers=ref.markers,
                expected_revision=1,
            )

        # Verify other user's workspace data is completely intact.
        assert db.scalars(select(Project).where(Project.owner_id == other.id)).all()[0].name == "Other Project"
        assert len(db.scalars(select(PlanActivity).where(PlanActivity.owner_id == other.id)).all()) == 1
        assert len(db.scalars(select(DailyReflection).where(DailyReflection.owner_id == other.id)).all()) == 1


def test_seed_user_workspace_missing_user_raises(db_engine):
    with Session(db_engine) as db:
        with pytest.raises(LookupError):
            seed_user_workspace(db, email="nobody@example.com", replace=True)
