"""Flask uygulamasının temel ve kayıt güvenliği testleri."""

import re
from uuid import uuid4

import pytest
from sqlalchemy import select, text
from werkzeug.security import check_password_hash

from app import create_app
from extensions import db
from models import RecoveryCode, User


def create_test_app():
    """Bellek içi SQLite kullanan test uygulaması oluşturur."""
    return create_app({
        "TESTING": True,
        "WTF_CSRF_ENABLED": False,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })


@pytest.fixture
def app():
    """HTTP istekleri dışında veritabanını hazırlar ve temizler."""
    application = create_test_app()
    with application.app_context():
        db.create_all()
    try:
        yield application
    finally:
        with application.app_context():
            db.session.remove()
            db.drop_all()


def registration_data(**changes):
    data = {
        "first_name": "Test",
        "last_name": "Aday",
        "email": f"aday-{uuid4().hex}@example.com",
        "password": "Guvenli123",
        "confirm_password": "Guvenli123",
    }
    data.update(changes)
    return data


def assert_counts(app, expected):
    with app.app_context():
        assert db.session.query(User).count() == expected
        assert db.session.query(RecoveryCode).count() == expected


def test_home_page():
    response = create_test_app().test_client().get("/")
    assert response.status_code == 200
    assert "ESE ATS" in response.get_data(as_text=True)


def test_sqlite_foreign_keys_enabled():
    application = create_test_app()
    with application.app_context():
        assert db.session.execute(text("PRAGMA foreign_keys")).scalar() == 1


def test_register_page():
    response = create_test_app().test_client().get("/register")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Aday Kaydı" in html
    assert "email" in html
    assert "password" in html


def test_candidate_registration_post(app):
    data = registration_data()
    response = app.test_client().post("/register", data=data)
    assert response.status_code == 201
    with app.app_context():
        user = db.session.execute(
            select(User).where(User.email == data["email"])
        ).scalar_one()
        assert user.first_name == "Test"
        assert user.last_name == "Aday"
        assert user.role == "candidate"
        assert user.password_hash != data["password"]
        assert check_password_hash(user.password_hash, data["password"])
        recovery = db.session.execute(
            select(RecoveryCode).where(RecoveryCode.user_id == user.id)
        ).scalar_one()
        assert recovery.code_hash


@pytest.mark.parametrize("mode", ["valid", "missing", "invalid"])
def test_registration_csrf(app, mode):
    app.config["WTF_CSRF_ENABLED"] = True
    client = app.test_client()
    page = client.get("/register")
    assert page.status_code == 200
    data = registration_data()
    if mode == "valid":
        tag = next(
            tag for tag in re.findall(r'<input\b[^>]*>', page.get_data(as_text=True))
            if 'name="csrf_token"' in tag
        )
        data["csrf_token"] = re.search(r'value="([^"]+)"', tag).group(1)
    elif mode == "invalid":
        data["csrf_token"] = "invalid-token"
    response = client.post("/register", data=data)
    if mode == "valid":
        assert response.status_code == 201
        assert_counts(app, 1)
    else:
        assert response.status_code in (200, 400)
        assert_counts(app, 0)


def test_registration_recovery_cache_headers(app):
    response = app.test_client().post("/register", data=registration_data())
    assert response.status_code == 201
    assert response.cache_control.private
    assert response.cache_control.no_store
    assert response.headers["Pragma"] == "no-cache"
    assert response.headers["Referrer-Policy"] == "no-referrer"


@pytest.mark.parametrize("role", ["hr", "admin"])
def test_registration_role_injection(app, role):
    data = registration_data(role=role)
    response = app.test_client().post("/register", data=data)
    assert response.status_code == 201
    with app.app_context():
        user = db.session.execute(
            select(User).where(User.email == data["email"])
        ).scalar_one()
        assert user.role == "candidate"


def test_duplicate_registration(app):
    client = app.test_client()
    data = registration_data()
    assert client.post("/register", data=data).status_code == 201
    response = client.post("/register", data=data)
    assert response.status_code in (200, 400, 409)
    assert_counts(app, 1)


@pytest.mark.parametrize("changes", [
    {"email": "invalid-email"},
    {"password": "Abc123", "confirm_password": "Abc123"},
    {"confirm_password": "Different123"},
    {"first_name": " "},
])
def test_invalid_registration_creates_no_records(app, changes):
    response = app.test_client().post(
        "/register", data=registration_data(**changes)
    )
    assert response.status_code in (200, 400)
    assert_counts(app, 0)


def test_registration_recovery_code_hash(app):
    client = app.test_client()
    response = client.post("/register", data=registration_data())
    assert response.status_code == 201
    match = re.search(
        r'<code\b[^>]*id="recovery-code"[^>]*>\s*([^<]+?)\s*</code>',
        response.get_data(as_text=True),
    )
    assert match
    code = match.group(1)
    with app.app_context():
        record = db.session.execute(select(RecoveryCode)).scalar_one()
        assert record.code_hash != code
        assert check_password_hash(record.code_hash, code)
        assert record.is_used is False
        assert record.used_at is None
    with client.session_transaction() as session:
        assert code not in repr(dict(session))