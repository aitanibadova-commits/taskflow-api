from datetime import date, timedelta

import pytest


@pytest.fixture
def pid(project):
    return project["id"]


def make_tasks(user, pid, specs):
    ids = []
    for spec in specs:
        r = user.post(f"/projects/{pid}/tasks", json=spec)
        assert r.status_code == 201, r.text
        ids.append(r.json()["id"])
    return ids


def test_crud(alice, pid):
    r = alice.post(f"/projects/{pid}/tasks", json={"title": "Write docs", "priority": "high"})
    task = r.json()
    assert task["status"] == "todo" and task["created_by_id"] == alice.id

    r = alice.patch(f"/projects/{pid}/tasks/{task['id']}", json={"status": "done"})
    assert r.json()["status"] == "done"
    assert alice.delete(f"/projects/{pid}/tasks/{task['id']}").status_code == 204
    assert alice.get(f"/projects/{pid}/tasks/{task['id']}").status_code == 404


def test_task_from_another_project_is_not_reachable(alice, pid):
    other = alice.post("/projects", json={"name": "Other"}).json()["id"]
    tid = make_tasks(alice, other, [{"title": "secret"}])[0]
    assert alice.get(f"/projects/{pid}/tasks/{tid}").status_code == 404


def test_assignee_must_be_member(alice, bob, pid):
    r = alice.post(f"/projects/{pid}/tasks", json={"title": "x", "assignee_id": bob.id})
    assert r.status_code == 422
    alice.post(f"/projects/{pid}/members", json={"email": bob.email})
    r = alice.post(f"/projects/{pid}/tasks", json={"title": "x", "assignee_id": bob.id})
    assert r.status_code == 201


def test_filters_search_and_mine(alice, bob, pid):
    alice.post(f"/projects/{pid}/members", json={"email": bob.email})
    make_tasks(alice, pid, [
        {"title": "Fix login bug", "priority": "urgent", "assignee_id": bob.id},
        {"title": "Design landing", "status": "in_progress"},
        {"title": "Write 100% coverage tests", "status": "review", "assignee_id": bob.id},
        {"title": "Deploy", "status": "done"},
    ])
    get = lambda **params: alice.get(f"/projects/{pid}/tasks", params=params).json()

    assert get(status=["todo", "review"])["total"] == 2
    assert get(priority="urgent")["items"][0]["title"] == "Fix login bug"
    assert get(q="LANDING")["total"] == 1
    assert get(q="100%")["total"] == 1  # LIKE wildcards are escaped
    assert get(q="%")["total"] == 1
    assert bob.get(f"/projects/{pid}/tasks", params={"mine": True}).json()["total"] == 2


def test_overdue(alice, pid):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    make_tasks(alice, pid, [
        {"title": "late", "due_date": yesterday},
        {"title": "late but done", "due_date": yesterday, "status": "done"},
        {"title": "fine", "due_date": tomorrow},
    ])
    r = alice.get(f"/projects/{pid}/tasks", params={"overdue": True}).json()
    assert [t["title"] for t in r["items"]] == ["late"]


def test_pagination_and_sorting(alice, pid):
    make_tasks(alice, pid, [{"title": f"t{i:02d}", "priority": p}
                            for i, p in enumerate(["low", "urgent", "medium", "high"] * 6)])
    page1 = alice.get(f"/projects/{pid}/tasks", params={"limit": 10, "sort": "title", "order": "asc"}).json()
    page3 = alice.get(f"/projects/{pid}/tasks", params={"limit": 10, "offset": 20, "sort": "title", "order": "asc"}).json()
    assert page1["total"] == 24
    assert [t["title"] for t in page1["items"]][:3] == ["t00", "t01", "t02"]
    assert len(page3["items"]) == 4

    by_prio = alice.get(f"/projects/{pid}/tasks", params={"sort": "priority", "limit": 6}).json()["items"]
    assert {t["priority"] for t in by_prio} == {"urgent"}

    assert alice.get(f"/projects/{pid}/tasks", params={"limit": 1000}).status_code == 422


def test_due_sort_puts_empty_dates_last(alice, pid):
    make_tasks(alice, pid, [{"title": "none"}, {"title": "soon", "due_date": "2030-01-01"},
                            {"title": "later", "due_date": "2031-01-01"}])
    for order in ("asc", "desc"):
        items = alice.get(f"/projects/{pid}/tasks", params={"sort": "due", "order": order}).json()["items"]
        assert items[-1]["title"] == "none"


def test_only_author_or_admin_deletes(alice, bob, make_user, pid):
    alice.post(f"/projects/{pid}/members", json={"email": bob.email})
    carol = make_user("Carol")
    alice.post(f"/projects/{pid}/members", json={"email": carol.email})
    tid = make_tasks(bob, pid, [{"title": "bob's"}])[0]
    assert carol.delete(f"/projects/{pid}/tasks/{tid}").status_code == 403
    assert alice.delete(f"/projects/{pid}/tasks/{tid}").status_code == 204


def test_comments(alice, pid):
    tid = make_tasks(alice, pid, [{"title": "discuss"}])[0]
    alice.post(f"/projects/{pid}/tasks/{tid}/comments", json={"body": "first"})
    alice.post(f"/projects/{pid}/tasks/{tid}/comments", json={"body": "second"})
    bodies = [c["body"] for c in alice.get(f"/projects/{pid}/tasks/{tid}/comments").json()]
    assert bodies == ["first", "second"]


def test_stats(alice, pid):
    yesterday = (date.today() - timedelta(days=1)).isoformat()
    make_tasks(alice, pid, [{"title": "a", "status": "done"}, {"title": "b", "status": "done"},
                            {"title": "c", "due_date": yesterday, "priority": "urgent"}, {"title": "d"}])
    s = alice.get(f"/projects/{pid}/stats").json()
    assert s["total"] == 4
    assert s["by_status"]["done"] == 2
    assert s["by_priority"]["urgent"] == 1
    assert s["overdue"] == 1
    assert s["completion_rate"] == 0.5


def test_deleting_project_cascades(alice, pid):
    tid = make_tasks(alice, pid, [{"title": "x"}])[0]
    alice.post(f"/projects/{pid}/tasks/{tid}/comments", json={"body": "y"})
    assert alice.delete(f"/projects/{pid}").status_code == 204
