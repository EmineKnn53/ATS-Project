"""Aday giriş formunun doğrulama testleri."""

import pytest

from app import create_app
from forms import LoginForm


@pytest.fixture
def login_app():
    """Form testleri için bağımsız Flask uygulaması oluşturur."""
    return create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "WTF_CSRF_ENABLED": False,
        }
    )


def test_login_form_valid_data(login_app):
    """Geçerli e-posta ve şifre kabul edilmelidir."""
    with login_app.test_request_context():
        form = LoginForm(
            data={
                "email": "aday@example.com",
                "password": "Guvenli123",
            }
        )

        assert form.validate() is True


@pytest.mark.parametrize(
    "email,password",
    [
        ("", "Guvenli123"),
        ("gecersiz-email", "Guvenli123"),
        ("aday@example.com", ""),
        ("", ""),
    ],
)
def test_login_form_invalid_data(login_app, email, password):
    """Eksik veya geçersiz giriş bilgileri reddedilmelidir."""
    with login_app.test_request_context():
        form = LoginForm(
            data={
                "email": email,
                "password": password,
            }
        )

        assert form.validate() is False


def test_login_form_has_required_fields(login_app):
    """Giriş formunda gerekli alanlar bulunmalıdır."""
    with login_app.test_request_context():
        form = LoginForm()

        assert hasattr(form, "email")
        assert hasattr(form, "password")
        assert hasattr(form, "submit")