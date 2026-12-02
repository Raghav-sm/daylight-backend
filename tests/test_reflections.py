from datetime import date


def test_reflection_round_trip_and_revision_conflict(client):
    day = date.today().isoformat()
    payload = {
        "word": "Steady",
        "paragraph": "A full day, with a little time to reset.",
        "person": "Maya",
        "curve": [{"x": 0, "y": 0.5}, {"x": 0.5, "y": 0.2}, {"x": 1, "y": 0.7}],
        "markers": [{"kind": "flare", "x": 0.5, "note": "The problem clicked"}],
        "expectedRevision": None,
    }
    saved = client.put(f"/reflections/{day}", json=payload)
    assert saved.status_code == 200
    reflection = saved.json()
    assert reflection["word"] == "Steady"
    assert reflection["curve"] == payload["curve"]
    assert reflection["markers"] == payload["markers"]
    assert reflection["revision"] == 1

    update_payload = {**payload, "paragraph": "Edited reflection", "expectedRevision": 1}
    updated = client.put(f"/reflections/{day}", json=update_payload)
    assert updated.status_code == 200
    assert updated.json()["revision"] == 2

    stale = client.put(f"/reflections/{day}", json=payload)
    assert stale.status_code == 409

    fetched = client.get(f"/reflections/{day}")
    assert fetched.json()["paragraph"] == "Edited reflection"


def test_empty_reflection_does_not_create_a_row_and_invalid_graph_is_rejected(client):
    day = date.today().isoformat()
    empty = client.put(
        f"/reflections/{day}",
        json={"word": "", "paragraph": "", "person": "", "curve": [], "markers": [], "expectedRevision": None},
    )
    assert empty.status_code == 200
    assert empty.json() is None
    assert client.get(f"/reflections/{day}").json() is None

    invalid_word = client.put(
        f"/reflections/{day}",
        json={"word": "two words", "curve": [], "markers": [], "expectedRevision": None},
    )
    assert invalid_word.status_code == 422

    invalid_marker = client.put(
        f"/reflections/{day}",
        json={
            "word": "Calm",
            "curve": [{"x": 0, "y": 0.5}, {"x": 0.5, "y": 0.2}],
            "markers": [{"kind": "shadow", "x": 0.8, "note": "Outside the drawn line"}],
            "expectedRevision": None,
        },
    )
    assert invalid_marker.status_code == 422


def test_reflection_delete_requires_matching_revision(client):
    day = date.today().isoformat()
    created = client.put(
        f"/reflections/{day}",
        json={"word": "Bright", "expectedRevision": None},
    ).json()
    conflict = client.delete(f"/reflections/{day}?expected_revision=7")
    assert conflict.status_code == 409
    deleted = client.delete(f"/reflections/{day}?expected_revision={created['revision']}")
    assert deleted.status_code == 204
    assert client.get(f"/reflections/{day}").json() is None
