"""Aday giriş doğrulama servisinin testleri."""

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from services.login_service import LoginError, authenticate_candidate
from models import User


@pytest.fixture
def login_app():
    """Testler için geçici SQLite veritabanı oluşturur."""
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def candidate(login_app):
    """Test için aday hesabı oluşturur."""
    with login_app.app_context():
        user = User(
            first_name="Test",
            last_name="Aday",
            email="aday@example.com",
            password_hash=generate_password_hash("Guvenli123"),
            role="candidate",
        )

        db.session.add(user)
        db.session.commit()

        return user.id


def test_login_success(login_app, candidate):
    """Doğru bilgilerle giriş yapılabilmelidir."""
    with login_app.app_context():
        user = authenticate_candidate(
            "aday@example.com",
            "Guvenli123",
        )

        assert user.id == candidate
        assert user.email == "aday@example.com"


def test_login_wrong_password(login_app, candidate):
    """Hatalı şifreyle giriş reddedilmelidir."""
    with login_app.app_context(), pytest.raises(LoginError):
        authenticate_candidate(
            "aday@example.com",
            "Yanlis123",
        )


def test_login_unknown_email(login_app):
    """Kayıtlı olmayan e-posta reddedilmelidir."""
    with login_app.app_context(), pytest.raises(LoginError):
        authenticate_candidate(
            "bilinmeyen@example.com",
            "Guvenli123",
        )


def test_login_email_normalization(login_app, candidate):
    """E-postadaki büyük harfler ve boşluklar düzeltilmelidir."""
    with login_app.app_context():
        user = authenticate_candidate(
            "  ADAY@EXAMPLE.COM  ",
            "Guvenli123",
        )

        assert user.id == candidate


def test_login_empty_password(login_app, candidate):
    """Boş şifreyle giriş reddedilmelidir."""
    with login_app.app_context(), pytest.raises(LoginError):
        authenticate_candidate(
            "aday@example.com",
            "",
        )
