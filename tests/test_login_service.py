"""Aday ve İK giriş doğrulama servisinin testleri."""

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from models import User
from services.login_service import (
    LoginError,
    authenticate_candidate,
    authenticate_hr,
    authenticate_user,
)


@pytest.fixture
def login_app():
    """Testler için geçici SQLite veritabanı oluşturur."""
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
    })
    with app.app_context():
        db.create_all()
    try:
        yield app
    finally:
        with app.app_context():
            db.session.remove()
            db.drop_all()


@pytest.fixture
def candidate(login_app):
    """Test için aday hesabı oluşturur."""
    with login_app.app_context():
        user = User(
            first_name="Test", last_name="Aday",
            email="aday@example.com",
            password_hash=generate_password_hash("Guvenli123"),
            role="candidate",
        )
        db.session.add(user)
        db.session.commit()
        return user.id


@pytest.fixture
def hr(login_app):
    """Test için İK hesabı oluşturur."""
    with login_app.app_context():
        user = User(
            first_name="Test", last_name="Yetkili",
            email="ik@example.com",
            password_hash=generate_password_hash("HrGuvenli123"),
            role="hr",
        )
        db.session.add(user)
        db.session.commit()
        return user.id


# Mevcut testler.
def test_login_success(login_app, candidate):
    with login_app.app_context():
        user = authenticate_candidate("aday@example.com", "Guvenli123")
        assert user.id == candidate
        assert user.email == "aday@example.com"


def test_login_wrong_password(login_app, candidate):
    with login_app.app_context(), pytest.raises(LoginError):
        authenticate_candidate("aday@example.com", "Yanlis123")


def test_login_unknown_email(login_app):
    with login_app.app_context(), pytest.raises(LoginError):
        authenticate_candidate("bilinmeyen@example.com", "Guvenli123")


def test_login_email_normalization(login_app, candidate):
    with login_app.app_context():
        user = authenticate_candidate("  ADAY@EXAMPLE.COM  ", "Guvenli123")
        assert user.id == candidate


def test_login_empty_password(login_app, candidate):
    with login_app.app_context(), pytest.raises(LoginError):
        authenticate_candidate("aday@example.com", "")


# Ek güvenlik testleri.
def test_hr_login_success(login_app, hr):
    with login_app.app_context():
        user = authenticate_hr("ik@example.com", "HrGuvenli123")
        assert user.id == hr
        assert user.role == "hr"


def test_hr_email_normalization(login_app, hr):
    with login_app.app_context():
        assert authenticate_hr("  IK@EXAMPLE.COM  ", "HrGuvenli123").id == hr


@pytest.mark.parametrize("role", ["admin", "", "HR", None, 1])
def test_invalid_role(login_app, candidate, role):
    with login_app.app_context(), pytest.raises(LoginError):
        authenticate_user("aday@example.com", "Guvenli123", role)


@pytest.mark.parametrize("email", ["", "   ", None, 123])
def test_invalid_email(login_app, candidate, email):
    with login_app.app_context(), pytest.raises(LoginError):
        authenticate_candidate(email, "Guvenli123")


@pytest.mark.parametrize("password", [None, 123, "   ", "guvenli123", "Guvenli123 "])
def test_invalid_password(login_app, candidate, password):
    with login_app.app_context(), pytest.raises(LoginError):
        authenticate_candidate("aday@example.com", password)


def test_candidate_cannot_authenticate_as_hr(login_app, candidate):
    with login_app.app_context(), pytest.raises(LoginError) as error:
        authenticate_hr("aday@example.com", "Guvenli123")
    assert "Bu hesap aday hesabıdır." in str(error.value)


def test_hr_cannot_authenticate_as_candidate(login_app, hr):
    with login_app.app_context(), pytest.raises(LoginError) as error:
        authenticate_candidate("ik@example.com", "HrGuvenli123")
    assert "Bu hesap İK Yetkilisi hesabıdır." in str(error.value)


@pytest.mark.parametrize("email,role", [
    ("aday@example.com", "candidate"),
    ("aday@example.com", "hr"),
    ("ik@example.com", "candidate"),
    ("ik@example.com", "hr"),
    ("bilinmeyen@example.com", "candidate"),
    ("bilinmeyen@example.com", "hr"),
])
def test_failed_login_generic_message(login_app, candidate, hr, email, role):
    with login_app.app_context(), pytest.raises(LoginError) as error:
        authenticate_user(email, "Yanlis123", role)
    assert str(error.value) == "E-posta veya şifre hatalı."