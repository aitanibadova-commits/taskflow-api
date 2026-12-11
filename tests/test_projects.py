def test_create_and_list(alice, project):
    assert project["role"] == "owner"
    r = alice.get("/projects")
    assert [p["name"] for p in r.json()] == ["Launch"]


def test_outsiders_get_404_not_403(bob, project):
    # do not reveal that the project exists
    assert bob.get(f"/projects/{project['id']}").status_code == 404
    assert bob.get(f"/projects/{project['id']}/tasks").status_code == 404


def test_member_roles(alice, bob, make_user, project):
    pid = project["id"]
    r = alice.post(f"/projects/{pid}/members", json={"email": bob.email, "role": "viewer"})
    assert r.status_code == 201
    assert bob.get(f"/projects/{pid}").json()["role"] == "viewer"

    # viewers can read but not write
    assert bob.post(f"/projects/{pid}/tasks", json={"title": "x"}).status_code == 403
    assert bob.patch(f"/projects/{pid}", json={"name": "Hacked"}).status_code == 403

    # nobody can create a second owner
    carol = make_user("Carol")
    r = alice.post(f"/projects/{pid}/members", json={"email": carol.email, "role": "owner"})
    assert r.status_code == 422


def test_admin_cannot_grant_admin_or_remove_owner(alice, bob, make_user, project):
    pid = project["id"]
    alice.post(f"/projects/{pid}/members", json={"email": bob.email, "role": "admin"})
    carol = make_user("Carol")
    assert bob.post(f"/projects/{pid}/members", json={"email": carol.email, "role": "admin"}).status_code == 403
    assert bob.post(f"/projects/{pid}/members", json={"email": carol.email, "role": "member"}).status_code == 201
    assert bob.delete(f"/projects/{pid}/members/{alice.id}").status_code == 400
    assert bob.delete(f"/projects/{pid}/members/{carol.id}").status_code == 204


def test_member_can_leave(alice, bob, project):
    pid = project["id"]
    alice.post(f"/projects/{pid}/members", json={"email": bob.email})
    assert bob.delete(f"/projects/{pid}/members/{bob.id}").status_code == 204
    assert bob.get(f"/projects/{pid}").status_code == 404


def test_only_owner_deletes(alice, bob, project):
    pid = project["id"]
    alice.post(f"/projects/{pid}/members", json={"email": bob.email, "role": "admin"})
    assert bob.delete(f"/projects/{pid}").status_code == 403
    assert alice.delete(f"/projects/{pid}").status_code == 204
    assert alice.get(f"/projects/{pid}").status_code == 404


def test_members_list_sorted_by_role(alice, bob, project):
    pid = project["id"]
    alice.post(f"/projects/{pid}/members", json={"email": bob.email, "role": "viewer"})
    roles = [m["role"] for m in alice.get(f"/projects/{pid}/members").json()]
    assert roles == ["owner", "viewer"]


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}
