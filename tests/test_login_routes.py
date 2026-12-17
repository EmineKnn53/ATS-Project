"""Aday ve İK yetkilisi giriş/çıkış işlemlerinin otomatik testleri."""

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from services.auth_service import register_candidate
from extensions import db
from models import User


@pytest.fixture
def client():
    """Geçici veritabanında bir aday ve bir İK hesabı oluşturur."""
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

        # Yalnızca test veritabanına eklenir; gerçek İK hesabı kullanılmaz.
        hr_user = User(
            first_name="Test",
            last_name="Yetkili",
            email="ik@example.com",
            password_hash=generate_password_hash("HrGuvenli123"),
            role="hr",
        )
        db.session.add(hr_user)
        db.session.commit()

        yield app.test_client()

        db.session.remove()
        db.drop_all()


# ------------------------------------------------------------
# Mevcut aday giriş/çıkış testleri
# ------------------------------------------------------------


def test_login_page_opens(client):
    """Aday giriş sayfası başarıyla açılmalıdır."""
    response = client.get("/login")

    assert response.status_code == 200
    assert "Aday hesabınızla giriş yapın." in response.get_data(as_text=True)


def test_candidate_login_success(client):
    """Doğru bilgilerle aday oturumu oluşturulmalıdır."""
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
    """Aday yanlış şifreyle giriş yapamamalıdır."""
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
    """Aday çıkış işlemi kullanıcı oturumunu temizlemelidir."""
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


# ------------------------------------------------------------
# Yeni İK giriş ve rol güvenliği testleri
# ------------------------------------------------------------


def test_hr_login_success(client):
    """İK rolüyle doğru girişte İK oturumu oluşturulmalıdır."""
    response = client.post(
        "/login",
        data={
            "role": "hr",
            "email": "ik@example.com",
            "password": "HrGuvenli123",
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/")

    with client.session_transaction() as session:
        assert session.get("user_id") is not None
        assert session.get("role") == "hr"


def test_hr_login_wrong_password(client):
    """İK hesabı yanlış şifreyle giriş yapamamalıdır."""
    response = client.post(
        "/login",
        data={
            "role": "hr",
            "email": "ik@example.com",
            "password": "Yanlis123",
        },
    )

    assert response.status_code == 200
    assert "E-posta veya şifre hatalı." in response.get_data(as_text=True)

    with client.session_transaction() as session:
        assert session.get("user_id") is None
        assert session.get("role") is None


def test_hr_account_on_candidate_tab(client):
    """İK hesabı aday sekmesinde doğru rol uyarısı almalıdır."""
    response = client.post(
        "/login",
        data={
            "role": "candidate",
            "email": "ik@example.com",
            "password": "HrGuvenli123",
        },
    )

    assert response.status_code == 200
    assert (
        "Bu hesap İK Yetkilisi hesabıdır. "
        "Lütfen İK Yetkilisi sekmesinden giriş yapın."
    ) in response.get_data(as_text=True)

    with client.session_transaction() as session:
        assert session.get("user_id") is None
        assert session.get("role") is None


def test_candidate_account_on_hr_tab(client):
    """Aday hesabı İK sekmesinde doğru rol uyarısı almalıdır."""
    response = client.post(
        "/login",
        data={
            "role": "hr",
            "email": "aday@example.com",
            "password": "Guvenli123",
        },
    )

    assert response.status_code == 200
    assert (
        "Bu hesap aday hesabıdır. "
        "Lütfen Aday sekmesinden giriş yapın."
    ) in response.get_data(as_text=True)

    with client.session_transaction() as session:
        assert session.get("user_id") is None
        assert session.get("role") is None


@pytest.mark.parametrize(
    "email, role",
    [
        ("ik@example.com", "candidate"),
        ("aday@example.com", "hr"),
    ],
)
def test_wrong_password_does_not_reveal_account_role(client, email, role):
    """Şifre yanlışken sistem hesabın gerçek rolünü açıklamamalıdır."""
    response = client.post(
        "/login",
        data={
            "role": role,
            "email": email,
            "password": "Yanlis123",
        },
    )

    body = response.get_data(as_text=True)
    assert response.status_code == 200
    assert "E-posta veya şifre hatalı." in body
    assert "Bu hesap İK Yetkilisi hesabıdır." not in body
    assert "Bu hesap aday hesabıdır." not in body

    with client.session_transaction() as session:
        assert session.get("user_id") is None
        assert session.get("role") is None


def test_hr_logout(client):
    """İK çıkış işleminden sonra rol ve kullanıcı oturumu silinmelidir."""
    client.post(
        "/login",
        data={
            "role": "hr",
            "email": "ik@example.com",
            "password": "HrGuvenli123",
        },
    )

    response = client.post("/logout")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")

    with client.session_transaction() as session:
        assert session.get("user_id") is None
        assert session.get("role") is None


def test_invalid_role_rejected(client):
    """İzin verilmeyen rol değeri girişe yol açmamalıdır."""
    response = client.post(
        "/login",
        data={
            "role": "admin",
            "email": "ik@example.com",
            "password": "HrGuvenli123",
        },
    )

    assert response.status_code == 200

    with client.session_transaction() as session:
        assert session.get("user_id") is None
        assert session.get("role") is None