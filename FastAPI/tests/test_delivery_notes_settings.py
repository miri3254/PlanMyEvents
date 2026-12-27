"""Ready-made delivery notes edited in Settings (user 2026-12-27)."""
from tests.test_deep_crud_flows import assert_ok, client, create_event  # noqa: F401 - shared client


def _save(client, notes):
    return assert_ok(client.put("/api/app-settings/delivery-notes", json={"notes": notes}), 200)


def _listed(client):
    return [n["note"] for n in assert_ok(client.get("/api/events/delivery-note-templates"), 200)]


def test_list_is_edited_and_existing_events_keep_their_text(client):
    first = _save(client, ["לבדוק מפות", " לבדוק נרות "])
    assert _listed(client) == ["לבדוק מפות", "לבדוק נרות"]
    e = create_event(client, name="notes-event", selected_delivery_note_template_ids=[first[0]["id"]])
    _save(client, ["לבדוק נרות", "לבדוק מפות לבנות"])
    assert _listed(client) == ["לבדוק נרות", "לבדוק מפות לבנות"]
    event = assert_ok(client.get(f"/api/events/{e['id']}"), 200)
    assert [n["note"] for n in event["delivery_notes"]] == ["לבדוק מפות"]
    # saving that event's form again still works, and a note that comes back is the same one
    assert_ok(client.put(f"/api/events/{e['id']}", json={"selected_delivery_note_template_ids": [first[0]["id"]]}), 200)
    assert _save(client, ["לבדוק מפות"])[0]["id"] == first[0]["id"]


def test_empty_note_is_refused(client):
    before = _listed(client)
    assert client.put("/api/app-settings/delivery-notes", json={"notes": ["  "]}).status_code == 422
    assert _listed(client) == before
