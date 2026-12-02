from datetime import date, timedelta
from uuid import uuid4


def test_legacy_import_is_retry_safe_and_removes_missing_links(client):
    day = (date.today() - timedelta(days=3)).isoformat()
    existing_reflection = client.put(
        f"/reflections/{day}",
        json={"word": "Server", "expectedRevision": None},
    )
    assert existing_reflection.status_code == 200

    payload = {
        "version": 1,
        "timeZone": "UTC",
        "activities": [{
            "id": str(uuid4()),
            "date": day,
            "title": "Imported activity",
            "startMinute": 600,
            "endMinute": 660,
            "note": "From the browser",
            "link": {"projectId": str(uuid4()), "taskId": str(uuid4())},
            "review": "done",
        }],
        "reflections": [{"date": day, "word": "Local", "paragraph": "Must not overwrite."}],
    }

    first = client.post("/daily-experience/import", json=payload)
    assert first.status_code == 200
    assert first.json() == {
        "activitiesImported": 1,
        "activitiesSkipped": 0,
        "reflectionsImported": 0,
        "reflectionsSkipped": 1,
        "linksRemoved": 1,
    }
    activity = client.get(f"/plan/activities?start={day}&end={day}").json()[0]
    assert activity["review"] == "done"
    assert activity["link"] is None
    assert client.get(f"/reflections/{day}").json()["word"] == "Server"

    retry = client.post("/daily-experience/import", json=payload)
    assert retry.status_code == 200
    assert retry.json()["activitiesImported"] == 0
    assert retry.json()["activitiesSkipped"] == 1
    assert len(client.get(f"/plan/activities?start={day}&end={day}").json()) == 1


def test_daily_experience_import_requires_csrf(client):
    csrf = client.headers.pop("X-CSRF-Token")
    result = client.post("/daily-experience/import", json={"version": 1, "timeZone": "UTC"})
    client.headers["X-CSRF-Token"] = csrf
    assert result.status_code == 403
