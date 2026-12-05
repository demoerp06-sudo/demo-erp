"""Cookie auth round trip, CSRF enforcement, bearer tokens for mobile, and health."""
from __future__ import annotations

from django.conf import settings
from rest_framework.test import APIClient

from tests.conftest import PASSWORD


def test_health_is_public(db):
    res = APIClient().get("/api/health")
    assert res.status_code == 200


def test_login_sets_httponly_cookies_and_me_works(campus):
    client = APIClient(enforce_csrf_checks=True)
    res = client.post("/api/auth/login", {"username": "admin", "password": PASSWORD}, format="json")
    assert res.status_code == 200, res.content
    assert "token" not in res.data  # web clients never see raw JWTs
    access = res.cookies[settings.AUTH_ACCESS_COOKIE_NAME]
    assert access["httponly"]
    me = client.get("/api/auth/me")
    assert me.status_code == 200
    assert me.data["user"]["role"] == "ADMIN"


def test_wrong_password_rejected(campus):
    res = APIClient().post("/api/auth/login", {"username": "admin", "password": "nope"}, format="json")
    assert res.status_code == 401
    assert "error" in res.data


def test_cookie_auth_requires_csrf_on_unsafe_methods(campus):
    client = APIClient(enforce_csrf_checks=True)
    login = client.post("/api/auth/login", {"username": "admin", "password": PASSWORD}, format="json")
    csrf = login.data["csrfToken"]
    payload = {"title": "Quiz", "mode": "OFFLINE", "class_id": campus.klass.id, "batch_id": campus.batch.id, "scheduled_date": "2026-12-10"}
    blocked = client.post("/api/tests", payload, format="json")
    assert blocked.status_code == 403
    allowed = client.post("/api/tests", payload, format="json", HTTP_X_CSRFTOKEN=csrf)
    assert allowed.status_code == 201, allowed.content


def test_logout_clears_cookies_even_with_expired_access_cookie(campus):
    client = APIClient(enforce_csrf_checks=True)
    client.post("/api/auth/login", {"username": "admin", "password": PASSWORD}, format="json")
    client.cookies[settings.AUTH_ACCESS_COOKIE_NAME] = "expired-or-garbage"
    res = client.post("/api/auth/logout")
    assert res.status_code == 200
    assert res.cookies[settings.AUTH_REFRESH_COOKIE_NAME].value == ""
    assert client.post("/api/auth/refresh").status_code == 401


def test_refresh_rotates_access_cookie(campus):
    client = APIClient()
    client.post("/api/auth/login", {"username": "admin", "password": PASSWORD}, format="json")
    del client.cookies[settings.AUTH_ACCESS_COOKIE_NAME]
    assert client.get("/api/auth/me").status_code in (401, 403)
    assert client.post("/api/auth/refresh").status_code == 200
    assert client.get("/api/auth/me").status_code == 200


def test_mobile_bearer_token_flow(campus):
    res = APIClient().post("/api/auth/login", {"username": "admin", "password": PASSWORD}, format="json", HTTP_X_CLIENT_TYPE="expo")
    token = res.data["token"]
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    assert client.get("/api/auth/me").status_code == 200


def test_unauthenticated_api_is_rejected(campus):
    assert APIClient().get("/api/tests").status_code in (401, 403)
    assert APIClient().get("/api/question-papers/saved").status_code in (401, 403)
