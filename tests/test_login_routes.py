"""Aday giriş ve çıkış işlemlerinin otomatik testleri."""

import pytest

from app import create_app
from auth_service import register_candidate
from extensions import db


@pytest.fixture
def client():
    """Geçici veritabanı kullanan Flask test istemcisi oluşturur."""
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )

    with app.app_context():
        db.create_all()

        register_candidate(
            first_name="Test",
            last_name="Aday",
            email="aday@example.com",
            password="Guvenli123",
        )

        yield app.test_client()

        db.session.remove()
        db.drop_all()


def test_login_page_opens(client):
    """Aday giriş sayfası başarıyla açılmalıdır."""
    response = client.get("/login")

    assert response.status_code == 200
    assert "Aday hesabınızla giriş yapın." in response.get_data(as_text=True)


def test_candidate_login_success(client):
    """Doğru bilgilerle giriş yapıldığında oturum oluşturulmalıdır."""
    response = client.post(
        "/login",
        data={
            "email": "aday@example.com",
            "password": "Guvenli123",
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")

    with client.session_transaction() as session:
        assert session.get("user_id") is not None
        assert session.get("role") == "candidate"


def test_candidate_login_wrong_password(client):
    """Yanlış şifreyle giriş yapılmamalıdır."""
    response = client.post(
        "/login",
        data={
            "email": "aday@example.com",
            "password": "Yanlis123",
        },
    )

    assert response.status_code == 200
    assert "E-posta veya şifre hatalı." in response.get_data(as_text=True)

    with client.session_transaction() as session:
        assert session.get("user_id") is None


def test_candidate_logout(client):
    """Çıkış işlemi kullanıcı oturumunu temizlemelidir."""
    client.post(
        "/login",
        data={
            "email": "aday@example.com",
            "password": "Guvenli123",
        },
    )

    response = client.post("/logout")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")

    with client.session_transaction() as session:
        assert session.get("user_id") is None
        assert session.get("role") is None
