from datetime import date, timedelta
from fastapi.testclient import TestClient

from app.main import app as fastapi_app


def activity_payload(day: date, **changes):
    payload = {
        "date": day.isoformat(),
        "title": "Practice DSA",
        "startMinute": 600,
        "endMinute": 660,
        "timeZone": "UTC",
        "note": "",
        "link": None,
    }
    payload.update(changes)
    return payload


def test_plan_activity_create_link_sparse_update_and_review(client):
    goal = client.post("/projects", json={"name": "Algorithms", "color": "amber"}).json()
    step = client.post(
        f"/projects/{goal['id']}/tasks",
        json={"title": "Practice DSA", "stageId": goal["stages"][0]["id"]},
    ).json()
    past_day = date.today() - timedelta(days=2)
    created = client.post(
        "/plan/activities",
        json=activity_payload(past_day, link={"projectId": goal["id"], "taskId": step["id"]}),
    )
    assert created.status_code == 201
    activity = created.json()
    assert activity["link"] == {
        "projectId": goal["id"],
        "taskId": step["id"],
        "goalName": "Algorithms",
        "stepTitle": "Practice DSA",
    }
    assert activity["review"] == "unreviewed"
    assert activity["revision"] == 1

    updated = client.patch(
        f"/plan/activities/{activity['id']}",
        json={"expectedRevision": 1, "title": "Review DSA patterns"},
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Review DSA patterns"
    assert updated.json()["startMinute"] == 600
    assert updated.json()["revision"] == 2

    stale = client.patch(
        f"/plan/activities/{activity['id']}",
        json={"expectedRevision": 1, "title": "Stale edit"},
    )
    assert stale.status_code == 409

    reviewed = client.patch(
        f"/plan/activities/{activity['id']}/review",
        json={"review": "done", "expectedRevision": 2},
    )
    assert reviewed.status_code == 200
    assert reviewed.json()["review"] == "done"
    assert reviewed.json()["revision"] == 3
    assert client.get(f"/tasks/{step['id']}").json()["completed"] is False
    assert client.delete(f"/tasks/{step['id']}").status_code == 204
    refreshed = client.get(f"/plan/activities?start={past_day.isoformat()}&end={past_day.isoformat()}").json()[0]
    assert refreshed["link"] is None


def test_plan_rejects_future_review_and_invalid_times(client):
    tomorrow = date.today() + timedelta(days=1)
    created = client.post("/plan/activities", json=activity_payload(tomorrow)).json()
    review = client.patch(
        f"/plan/activities/{created['id']}/review",
        json={"review": "done", "expectedRevision": 1},
    )
    assert review.status_code == 409

    invalid = client.post(
        "/plan/activities",
        json=activity_payload(tomorrow, endMinute=600),
    )
    assert invalid.status_code == 422


def test_plan_week_summary_counts_only_finished_day_activities(client):
    today = date.today()
    monday = today - timedelta(days=today.weekday())
    week_start = monday if monday < today else monday - timedelta(days=7)
    finished_day = week_start
    first = client.post("/plan/activities", json=activity_payload(finished_day, title="Done")).json()
    second = client.post("/plan/activities", json=activity_payload(finished_day, title="Not done", startMinute=700, endMinute=760)).json()
    client.post("/plan/activities", json=activity_payload(today + timedelta(days=2), title="Future"))

    client.patch(
        f"/plan/activities/{first['id']}/review",
        json={"review": "done", "expectedRevision": 1},
    )
    client.patch(
        f"/plan/activities/{second['id']}/review",
        json={"review": "not-done", "expectedRevision": 1},
    )

    summary = client.get(
        f"/plan/summary?weekStart={week_start.isoformat()}&timeZone=UTC"
    )
    assert summary.status_code == 200
    data = summary.json()
    day = next(item for item in data["days"] if item["date"] == finished_day.isoformat())
    assert day["total"] == 2
    assert day["done"] == 1
    assert day["eligible"] == 2
    assert day["percentage"] == 50
    assert data["week"]["done"] == 1
    assert data["week"]["eligible"] == 2
    assert data["week"]["percentage"] == 50


def test_plan_requires_authentication_and_csrf(client):
    client.cookies.clear()
    assert client.get("/plan/activities?start=2026-11-01&end=2026-11-07").status_code == 401


def test_plan_and_reflection_data_are_owner_scoped(client):
    day = date.today() - timedelta(days=1)
    activity = client.post("/plan/activities", json=activity_payload(day)).json()
    reflection = client.put(
        f"/reflections/{day.isoformat()}",
        json={"word": "Private", "expectedRevision": None},
    ).json()

    with TestClient(fastapi_app) as other_client:
        registration = other_client.post(
            "/auth/register",
            headers={"Origin": "http://localhost:3000"},
            json={"name": "Other User", "email": "other@example.com", "password": "other-password-1234"},
        )
        assert registration.status_code == 201
        other_client.headers.update({
            "Origin": "http://localhost:3000",
            "X-CSRF-Token": registration.json()["csrfToken"],
        })
        assert other_client.get(f"/plan/activities?start={day.isoformat()}&end={day.isoformat()}").json() == []
        assert other_client.patch(
            f"/plan/activities/{activity['id']}",
            json={"expectedRevision": 1, "title": "Attempted access"},
        ).status_code == 404
        assert other_client.get(f"/reflections/{day.isoformat()}").json() is None

    assert client.get(f"/reflections/{day.isoformat()}").json()["id"] == reflection["id"]

