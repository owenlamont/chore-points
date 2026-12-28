import pytest


def create(admin, *, recurring=None):
    response = admin.post(
        "/api/admin/chores",
        json={
            "title": "Bins",
            "points": 5,
            "dueOn": "2026-11-01",
            "assigneeIds": [2] if recurring == "rotate" else [2, 3],
            "recurrence": {"everyDays": 1, "assignmentMode": recurring}
            if recurring
            else None,
        },
    )
    assert response.status_code == 201
    return f"/api/admin/chores/{response.json()['id']}", response.json()["id"]


def test_admin_edits_value_of_waiting_claim(admin, member, sign_in):
    path, chore_id = create(admin)
    assert member.post(f"/api/chores/{chore_id}/submit", json={}).status_code == 200
    assert (
        sign_in("other@example.com")
        .post(f"/api/chores/{chore_id}/submit", json={})
        .status_code
        == 200
    )
    assert admin.patch(path, json={"assigneeIds": [2]}).status_code == 409
    edit = admin.patch(
        path, json={"title": "Sweep", "points": 9, "dueOn": "2026-11-02"}
    )
    assert edit.status_code == 200
    assert (edit.json()["title"], edit.json()["dueOn"]) == ("Sweep", "2026-11-02")
    assert admin.post(f"{path}/claims/2/approve", json={}).status_code == 200
    settlement = admin.post(f"{path}/claims/3/approve", json={}).json()
    assert [claim["creditedPoints"] for claim in settlement["assignments"]] == [5, 5]
    assert admin.patch(path, json={"points": 1}).status_code == 409


@pytest.mark.parametrize(
    ("approved", "settled", "earned"),
    [
        pytest.param(False, False, 0, id="waiting"),
        pytest.param(True, False, 0, id="payout-pending"),
        pytest.param(True, True, 5, id="settled"),
    ],
)
def test_delete_hides_chore_and_preserves_ledger(
    admin, member, sign_in, approved, settled, earned
):
    path, chore_id = create(admin)
    own_path = f"/api/chores/{chore_id}/submit"
    other = sign_in("other@example.com")
    assert member.post(own_path, json={}).status_code == 200
    assert other.post(own_path, json={}).status_code == 200
    if approved:
        assert admin.post(f"{path}/claims/2/approve", json={}).status_code == 200
    if settled:
        assert admin.post(f"{path}/claims/3/reject", json={}).status_code == 200
    assert member.get("/api/balance").json()["earnedPoints"] == earned

    assert admin.request("DELETE", path, json={}).json() == {"ids": [chore_id]}
    assert admin.get("/api/admin/chores").json() == []
    assert member.get("/api/chores").json() == []
    assert admin.patch(path, json={"title": "Hidden"}).status_code == 404
    assert admin.request("DELETE", path, json={}).status_code == 404
    assert admin.post(f"{path}/claims/3/approve", json={}).status_code == 404
    assert admin.post(f"{path}/claims/3/reject", json={}).status_code == 404
    assert member.post(own_path, json={}).status_code == 404
    assert member.get("/api/balance").json()["earnedPoints"] == earned


def test_future_requires_a_recurring_chore_and_admin(admin, member):
    path, _ = create(admin)
    assert member.patch(path, json={"title": "Hidden"}).status_code == 403
    assert member.request("DELETE", path, json={}).status_code == 403
    assert (
        admin.patch(path, json={"title": "Future", "scope": "future"}).status_code
        == 422
    )
    assert admin.request("DELETE", path, json={"scope": "future"}).status_code == 422
    assert admin.get("/api/admin/chores").json()[0]["title"] == "Bins"
    assert (
        admin.request(
            "DELETE", path, headers={"Content-Type": "application/json"}
        ).status_code
        == 200
    )


def test_future_rotation_edit_keeps_assignees(admin):
    path, _ = create(admin, recurring="rotate")
    assert (
        admin.patch(path, json={"scope": "future", "assigneeIds": [3]}).status_code
        == 422
    )
    assert (
        admin.patch(path, json={"scope": "future", "title": "Sweep"}).status_code == 200
    )


@pytest.mark.parametrize(
    "edit",
    [
        pytest.param({"scope": "this"}, id="no-edits"),
        pytest.param({"dueOn": None}, id="null"),
        pytest.param({"assigneeIds": [2, 2]}, id="duplicate"),
    ],
)
def test_chore_edit_requires_a_valid_change(admin, edit):
    path, _ = create(admin)
    assert admin.patch(path, json=edit).status_code == 422
