import itertools

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app

_emails = itertools.count(1)


@pytest.fixture
def settings():
    return Settings(database_url="sqlite://", jwt_secret="test-secret-that-is-long-enough-for-hs256", rate_limit_per_minute=10_000,
                    login_rate_limit_per_minute=10_000)


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


class UserHandle:
    def __init__(self, client, email, password, name):
        self.client, self.email, self.password, self.name = client, email, password, name
        r = client.post("/auth/register", json={"email": email, "password": password, "name": name})
        assert r.status_code == 201, r.text
        self.id = r.json()["id"]
        self.tokens = self.login()

    def login(self):
        r = self.client.post("/auth/login", data={"username": self.email, "password": self.password})
        assert r.status_code == 200, r.text
        return r.json()

    @property
    def headers(self):
        return {"Authorization": f"Bearer {self.tokens['access_token']}"}

    def get(self, url, **kw):
        return self.client.get(url, headers=self.headers, **kw)

    def post(self, url, **kw):
        return self.client.post(url, headers=self.headers, **kw)

    def patch(self, url, **kw):
        return self.client.patch(url, headers=self.headers, **kw)

    def delete(self, url, **kw):
        return self.client.delete(url, headers=self.headers, **kw)


@pytest.fixture
def make_user(client):
    def make(name="User"):
        n = next(_emails)
        return UserHandle(client, f"user{n}@example.com", "s3cure-pass", f"{name} {n}")
    return make


@pytest.fixture
def alice(make_user):
    return make_user("Alice")


@pytest.fixture
def bob(make_user):
    return make_user("Bob")


@pytest.fixture
def project(alice):
    r = alice.post("/projects", json={"name": "Launch", "description": "Website launch"})
    assert r.status_code == 201
    return r.json()
