"""Aday ve İK giriş formunun doğrulama testleri."""

import pytest

from app import create_app
from forms import LoginForm


@pytest.fixture
def login_app():
    """Form testleri için bağımsız Flask uygulaması oluşturur."""
    return create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "WTF_CSRF_ENABLED": False,
    })


def test_login_form_valid_data(login_app):
    with login_app.test_request_context():
        form = LoginForm(data={
            "email": "aday@example.com", "password": "Guvenli123",
        })
        assert form.validate() is True


@pytest.mark.parametrize("email,password", [
    ("", "Guvenli123"),
    ("gecersiz-email", "Guvenli123"),
    ("aday@example.com", ""),
    ("", ""),
])
def test_login_form_invalid_data(login_app, email, password):
    with login_app.test_request_context():
        form = LoginForm(data={"email": email, "password": password})
        assert form.validate() is False


def test_login_form_has_required_fields(login_app):
    with login_app.test_request_context():
        form = LoginForm()
        for field in ("email", "password", "submit", "role"):
            assert hasattr(form, field)


def test_login_form_default_role(login_app):
    with login_app.test_request_context():
        assert LoginForm().role.data == "candidate"


@pytest.mark.parametrize("role", ["candidate", "hr"])
def test_login_form_valid_role(login_app, role):
    with login_app.test_request_context():
        form = LoginForm(data={
            "role": role, "email": "aday@example.com",
            "password": "Guvenli123",
        })
        assert form.validate() is True


@pytest.mark.parametrize("role", ["", "admin", "HR", " ", "manager"])
def test_login_form_invalid_role(login_app, role):
    with login_app.test_request_context():
        form = LoginForm(data={
            "role": role, "email": "aday@example.com",
            "password": "Guvenli123",
        })
        assert form.validate() is False
        assert form.role.errors


@pytest.mark.parametrize("password", [" ", "   ", "\t\n"])
def test_login_form_whitespace_password(login_app, password):
    with login_app.test_request_context():
        form = LoginForm(data={
            "email": "aday@example.com", "password": password,
        })
        assert form.validate() is False
        assert form.password.errors


def test_login_form_email_length_exceeded(login_app):
    email = "a" * 64 + "@" + ".".join(["b" * 63] * 3) + ".com"
    assert len(email) > 254
    with login_app.test_request_context():
        form = LoginForm(data={"email": email, "password": "Guvenli123"})
        assert form.validate() is False
        assert form.email.errors


@pytest.mark.parametrize("field", ["email", "password"])
def test_login_form_missing_field(login_app, field):
    data = {"email": "aday@example.com", "password": "Guvenli123"}
    del data[field]
    with login_app.test_request_context():
        form = LoginForm(data=data)
        assert form.validate() is False
        assert getattr(form, field).errors