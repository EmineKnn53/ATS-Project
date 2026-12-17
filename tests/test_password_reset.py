"""Aday sifre kurtarma isleminin otomatik testleri."""

import pytest
from sqlalchemy import select
from werkzeug.security import check_password_hash, generate_password_hash

from app import create_app
from extensions import db
from models import RecoveryCode, User
from services.auth_service import register_candidate
from services.password_reset_service import INVALID_RECOVERY_MESSAGE


@pytest.fixture
def reset_client():
    """Gecici veritabani ve tek kullanimlik kurtarma kodu olusturur."""
    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )

    with app.app_context():
        db.create_all()

        _, recovery_code = register_candidate(
            first_name="Test",
            last_name="Aday",
            email="testaday@example.com",
            password="EskiSifre123",
        )

        db.session.add(
            User(
                first_name="Test",
                last_name="IK",
                email="ik@example.com",
                password_hash=generate_password_hash("IkSifre123"),
                role="hr",
            )
        )
        db.session.commit()

        yield app.test_client(), recovery_code

        db.session.remove()
        db.drop_all()


def reset_data(recovery_code, **changes):
    """Gecerli sifre sifirlama formu verilerini olusturur."""
    data = {
        "email": "testaday@example.com",
        "recovery_code": recovery_code,
        "new_password": "YeniSifre123",
        "confirm_password": "YeniSifre123",
    }
    data.update(changes)
    return data


def test_forgot_password_page_opens(reset_client):
    """Sifremi Unuttum ekrani acilabilmelidir."""
    client, _ = reset_client
    response = client.get("/forgot-password")

    assert response.status_code == 200
    assert "Şifremi Unuttum" in response.get_data(as_text=True)


def test_reset_success_changes_password_and_marks_code_used(reset_client):
    """Basarili islem sifreyi degistirir ve kodu tuketir."""
    client, recovery_code = reset_client
    response = client.post("/forgot-password", data=reset_data(recovery_code))

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")

    user = db.session.execute(
        select(User).where(User.email == "testaday@example.com")
    ).scalar_one()
    record = db.session.execute(
        select(RecoveryCode).where(RecoveryCode.user_id == user.id)
    ).scalar_one()

    assert check_password_hash(user.password_hash, "YeniSifre123")
    assert not check_password_hash(user.password_hash, "EskiSifre123")
    assert record.is_used is True
    assert record.used_at is not None


def test_recovery_code_cannot_be_used_twice(reset_client):
    """Kullanilmis kurtarma koduyla ikinci sifre degisikligi reddedilir."""
    client, recovery_code = reset_client

    first = client.post("/forgot-password", data=reset_data(recovery_code))
    second = client.post(
        "/forgot-password",
        data=reset_data(
            recovery_code,
            new_password="BaskaSifre123",
            confirm_password="BaskaSifre123",
        ),
    )

    assert first.status_code == 302
    assert second.status_code == 200
    assert INVALID_RECOVERY_MESSAGE in second.get_data(as_text=True)

    user = db.session.execute(
        select(User).where(User.email == "testaday@example.com")
    ).scalar_one()
    assert check_password_hash(user.password_hash, "YeniSifre123")
    assert not check_password_hash(user.password_hash, "BaskaSifre123")


def test_wrong_recovery_code_is_rejected(reset_client):
    """Yanlis kurtarma kodu sifreyi degistirememelidir."""
    client, _ = reset_client
    response = client.post(
        "/forgot-password", data=reset_data("gecersiz-kurtarma-kodu")
    )

    assert response.status_code == 200
    assert INVALID_RECOVERY_MESSAGE in response.get_data(as_text=True)

    user = db.session.execute(
        select(User).where(User.email == "testaday@example.com")
    ).scalar_one()
    assert check_password_hash(user.password_hash, "EskiSifre123")


def test_unknown_email_is_rejected(reset_client):
    """Kayitli olmayan e-posta ayni genel hata mesajini gostermelidir."""
    client, recovery_code = reset_client
    response = client.post(
        "/forgot-password",
        data=reset_data(recovery_code, email="yok@example.com"),
    )

    assert response.status_code == 200
    assert INVALID_RECOVERY_MESSAGE in response.get_data(as_text=True)


def test_weak_new_password_is_rejected(reset_client):
    """Sekiz karakterden kisa sifre kabul edilmemelidir."""
    client, recovery_code = reset_client
    response = client.post(
        "/forgot-password",
        data=reset_data(
            recovery_code, new_password="Abc123", confirm_password="Abc123"
        ),
    )

    assert response.status_code == 200
    assert "Şifre en az 8 karakter olmalıdır." in response.get_data(as_text=True)

    user = db.session.execute(
        select(User).where(User.email == "testaday@example.com")
    ).scalar_one()
    assert check_password_hash(user.password_hash, "EskiSifre123")


def test_password_confirmation_must_match(reset_client):
    """Yeni sifre ve tekrari farkliysa sifre degismemelidir."""
    client, recovery_code = reset_client
    response = client.post(
        "/forgot-password",
        data=reset_data(recovery_code, confirm_password="FarkliSifre123"),
    )

    assert response.status_code == 200
    assert "Şifreler birbiriyle eşleşmiyor." in response.get_data(as_text=True)


def test_hr_account_cannot_use_candidate_password_reset(reset_client):
    """IK hesaplari aday kurtarma ekranindan sifre degistirememelidir."""
    client, recovery_code = reset_client
    response = client.post(
        "/forgot-password",
        data=reset_data(recovery_code, email="ik@example.com"),
    )

    assert response.status_code == 200
    assert INVALID_RECOVERY_MESSAGE in response.get_data(as_text=True)

    hr_user = db.session.execute(
        select(User).where(User.email == "ik@example.com")
    ).scalar_one()
    assert check_password_hash(hr_user.password_hash, "IkSifre123")