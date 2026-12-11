from datetime import timedelta

from app.security import create_token, decode_token, hash_password, verify_password


def test_password_hashing():
    h = hash_password("correct horse 1")
    assert h.startswith("scrypt$")
    assert verify_password("correct horse 1", h)
    assert not verify_password("wrong", h)
    assert hash_password("same") != hash_password("same")  # random salt
    assert not verify_password("x", "garbage")


def test_register_login_me(client, alice):
    r = client.get("/auth/me", headers=alice.headers)
    assert r.status_code == 200
    assert r.json()["email"] == alice.email
    assert "password" not in r.text


def test_duplicate_email_is_case_insensitive(client, alice):
    r = client.post("/auth/register", json={"email": alice.email.upper(), "password": "an0ther-pass", "name": "X"})
    assert r.status_code == 409


def test_weak_password_rejected(client):
    for pw in ["short1", "onlyletters", "12345678901"]:
        r = client.post("/auth/register", json={"email": "w@example.com", "password": pw, "name": "W"})
        assert r.status_code == 422


def test_login_errors_do_not_reveal_which_part_was_wrong(client, alice):
    wrong_pw = client.post("/auth/login", data={"username": alice.email, "password": "nope-nope-1"})
    no_user = client.post("/auth/login", data={"username": "ghost@example.com", "password": "nope-nope-1"})
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json() == no_user.json()


def test_requires_token(client):
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer junk"}).status_code == 401


def test_refresh_token_cannot_be_used_as_access(client, alice):
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {alice.tokens['refresh_token']}"})
    assert r.status_code == 401


def test_expired_token(client, alice, settings):
    expired = create_token(alice.id, "access", settings.jwt_secret, timedelta(seconds=-1))
    r = client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"})
    assert r.status_code == 401
    assert r.json()["detail"] == "token expired"


def test_refresh_and_logout_everywhere(client, alice):
    r = client.post("/auth/refresh", json={"refresh_token": alice.tokens["refresh_token"]})
    assert r.status_code == 200
    new = r.json()
    assert decode_token(new["access_token"], "test-secret-that-is-long-enough-for-hs256", "access")["sub"] == str(alice.id)

    alice.tokens = new
    assert alice.post("/auth/logout-all").status_code == 204
    # every refresh token issued before is now dead
    r = client.post("/auth/refresh", json={"refresh_token": new["refresh_token"]})
    assert r.status_code == 401


def test_login_rate_limit():
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app

    app = create_app(Settings(database_url="sqlite://", jwt_secret="x" * 32, login_rate_limit_per_minute=3))
    with TestClient(app) as c:
        codes = [c.post("/auth/login", data={"username": "a@b.co", "password": "x"}).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401]
    assert codes[3:] == [429, 429]
