"""Aday ve İK yetkilisi giriş/çıkış işlemlerinin otomatik testleri."""

import re
from html import unescape

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from services.auth_service import register_candidate
from extensions import db
from models import User


@pytest.fixture
def client():
    """Geçici veritabanında bir aday ve bir İK hesabı oluşturur."""
    app = create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SESSION_COOKIE_SECURE": False,
    })
    with app.app_context():
        db.create_all()
        register_candidate(first_name="Test", last_name="Aday", email="aday@example.com", password="Guvenli123")
        db.session.add(User(first_name="Test", last_name="Yetkili",
                            email="ik@example.com", role="hr",
                            password_hash=generate_password_hash("HrGuvenli123")))
        db.session.commit()

    try:
        yield app.test_client()
    finally:
        with app.app_context():
            db.session.remove()
            db.drop_all()


def login_data(role="candidate"):
    if role == "hr":
        return dict(role=role, email="ik@example.com", password="HrGuvenli123")
    return dict(role=role, email="aday@example.com", password="Guvenli123")


def assert_logged_out(client):
    with client.session_transaction() as session:
        assert session.get("user_id") is None
        assert session.get("role") is None


def assert_logged_in(client, role):
    with client.session_transaction() as session:
        assert session.get("user_id") is not None
        assert session.get("role") == role


def test_login_page_opens(client):
    response = client.get("/login")
    assert response.status_code == 200
    assert "Aday hesabınızla giriş yapın." in response.get_data(as_text=True)


def test_candidate_login_success(client):
    data = login_data()
    del data["role"]
    response = client.post("/login", data=data)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")
    assert_logged_in(client, "candidate")


def test_candidate_login_wrong_password(client):
    data = login_data()
    del data["role"]
    data["password"] = "Yanlis123"
    response = client.post("/login", data=data)
    assert response.status_code == 200
    assert "E-posta veya şifre hatalı." in response.get_data(as_text=True)
    assert_logged_out(client)


def test_candidate_logout(client):
    client.post("/login", data=login_data())
    response = client.post("/logout")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    assert_logged_out(client)


def test_hr_login_success(client):
    response = client.post("/login", data=login_data("hr"))
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")
    assert_logged_in(client, "hr")


def test_hr_login_wrong_password(client):
    data = login_data("hr")
    data["password"] = "Yanlis123"
    response = client.post("/login", data=data)
    assert response.status_code == 200
    assert "E-posta veya şifre hatalı." in response.get_data(as_text=True)
    assert_logged_out(client)


def test_hr_account_on_candidate_tab(client):
    data = login_data("hr")
    data["role"] = "candidate"
    response = client.post("/login", data=data)
    assert response.status_code == 200
    assert ("Bu hesap İK Yetkilisi hesabıdır. "
            "Lütfen İK Yetkilisi sekmesinden giriş yapın.") in response.get_data(as_text=True)
    assert_logged_out(client)


def test_candidate_account_on_hr_tab(client):
    data = login_data()
    data["role"] = "hr"
    response = client.post("/login", data=data)
    assert response.status_code == 200
    assert ("Bu hesap aday hesabıdır. "
            "Lütfen Aday sekmesinden giriş yapın.") in response.get_data(as_text=True)
    assert_logged_out(client)


@pytest.mark.parametrize("email, role", [("ik@example.com", "candidate"),
                                        ("aday@example.com", "hr")])
def test_wrong_password_does_not_reveal_account_role(client, email, role):
    response = client.post("/login", data=dict(role=role, email=email, password="Yanlis123"))
    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "E-posta veya şifre hatalı." in body
    assert "Bu hesap İK Yetkilisi hesabıdır." not in body
    assert "Bu hesap aday hesabıdır." not in body
    assert_logged_out(client)


def test_hr_logout(client):
    client.post("/login", data=login_data("hr"))
    response = client.post("/logout")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    assert_logged_out(client)


def test_invalid_role_rejected(client):
    data = login_data("hr")
    data["role"] = "admin"
    assert client.post("/login", data=data).status_code == 200
    assert_logged_out(client)


# Ek güvenlik testleri.

def extract_csrf(response, logout=False):
    body = response.get_data(as_text=True)
    if logout:
        match = re.search(r'<form\b[^>]*action="/logout"[^>]*>(.*?)</form>', body, re.S)
        assert match, "Çıkış formu bulunamadı"
        body = match.group(1)
    for tag in re.findall(r'<input\b[^>]*>', body):
        if re.search(r'name="csrf_token"', tag):
            value = re.search(r'value="([^"]+)"', tag)
            assert value
            return unescape(value.group(1))
    pytest.fail("CSRF token bulunamadı")


@pytest.mark.parametrize("role,path", [("candidate", "/jobs"), ("hr", "/hr/dashboard")])
@pytest.mark.parametrize("mode", ["valid", "missing", "invalid"])
def test_logout_csrf(client, role, path, mode):
    client.application.config["WTF_CSRF_ENABLED"] = True
    data = login_data(role)
    data["csrf_token"] = extract_csrf(client.get("/login"))
    assert client.post("/login", data=data).status_code == 302
    page = client.get(path)
    assert page.status_code == 200
    token = extract_csrf(page, logout=True)
    payload = {"csrf_token": token if mode == "valid" else "invalid"} if mode != "missing" else {}
    response = client.post("/logout", data=payload)
    if mode == "valid":
        assert response.status_code == 302
        assert response.headers["Location"].endswith("/login")
        assert_logged_out(client)
        assert client.get(path).status_code == 302
    else:
        assert response.status_code == 400
        assert_logged_in(client, role)
        assert client.get(path).status_code == 200


@pytest.mark.parametrize("path", ["/jobs", "/hr/dashboard"])
def test_anonymous_protected_page(client, path):
    response = client.get(path)
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


@pytest.mark.parametrize("role,path", [("candidate", "/hr/dashboard"), ("hr", "/jobs")])
def test_cross_role_access_denied(client, role, path):
    assert client.post("/login", data=login_data(role)).status_code == 302
    assert client.get(path).status_code == 403
    assert_logged_in(client, role)


@pytest.mark.parametrize("user_id,role", [(999999, "candidate"), ("1", "candidate"), (True, "candidate"), (1, "admin")])
def test_invalid_session_cleared(client, user_id, role):
    with client.session_transaction() as session:
        session.update(user_id=user_id, role=role)
    response = client.get("/jobs")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")
    assert_logged_out(client)


def test_database_role_mismatch_cleared(client):
    client.post("/login", data=login_data())
    with client.session_transaction() as session:
        session["role"] = "hr"
    assert client.get("/hr/dashboard").status_code == 302
    assert_logged_out(client)


def test_login_clears_previous_session(client):
    with client.session_transaction() as session:
        session["stale_key"] = "old"
        session.permanent = True
    assert client.post("/login", data=login_data()).status_code == 302
    with client.session_transaction() as session:
        assert "stale_key" not in session
        assert not session.permanent


@pytest.mark.parametrize("role,path", [("candidate", "/jobs"), ("hr", "/hr/dashboard")])
def test_parallel_sessions(client, role, path):
    other = client.application.test_client()
    for browser in (client, other):
        assert browser.post("/login", data=login_data(role)).status_code == 302
        assert browser.get(path).status_code == 200
    assert client.post("/logout").status_code == 302
    assert_logged_out(client)
    assert_logged_in(other, role)
    assert other.get(path).status_code == 200


@pytest.mark.parametrize("secure", [False, True])
def test_session_cookie_security(client, secure):
    client.application.config["SESSION_COOKIE_SECURE"] = secure
    response = client.post("/login", data=login_data(), base_url="https://localhost" if secure else "http://localhost")
    assert response.status_code == 302
    cookie = next(c for c in response.headers.getlist("Set-Cookie") if c.startswith(client.application.config["SESSION_COOKIE_NAME"] + "="))
    attributes = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert "httponly" in attributes
    assert "samesite=lax" in attributes
    assert ("secure" in attributes) == secure
    assert not any(a.startswith(("expires=", "max-age=")) for a in attributes)


@pytest.mark.parametrize("role,path", [("candidate", "/jobs"), ("hr", "/hr/dashboard")])
def test_protected_page_no_store(client, role, path):
    client.post("/login", data=login_data(role))
    response = client.get(path)
    assert response.status_code == 200
    assert response.cache_control.private
    assert response.cache_control.no_store


def test_logout_get_not_allowed(client):
    client.post("/login", data=login_data())
    assert client.get("/logout").status_code == 405
    assert_logged_in(client, "candidate")