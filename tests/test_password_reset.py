"""Aday sifre kurtarma isleminin otomatik testleri."""

import re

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


def candidate():
    """Test adayini getirir."""
    return db.session.execute(
        select(User).where(User.email == "testaday@example.com")
    ).scalar_one()


def recovery_record():
    """Adayin tek kurtarma kaydini getirir."""
    return db.session.execute(
        select(RecoveryCode).where(RecoveryCode.user_id == candidate().id)
    ).scalar_one()


def displayed_code(response):
    """Basarili yanittaki yeni kurtarma kodunu ayiklar."""
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Yeni Kurtarma Kodunuz" in html
    match = re.search(r'<code[^>]*id="recovery-code"[^>]*>([^<]+)</code>', html)
    assert match is not None
    code = match.group(1).strip()
    assert code
    return code


def test_forgot_password_page_opens(reset_client):
    client, _ = reset_client
    response = client.get("/forgot-password")
    assert response.status_code == 200
    assert "Şifremi Unuttum" in response.get_data(as_text=True)


def test_reset_success_changes_password_and_rotates_code(reset_client):
    client, old_code = reset_client
    old_id = recovery_record().id
    response = client.post("/forgot-password", data=reset_data(old_code))
    new_code = displayed_code(response)
    record = recovery_record()
    assert check_password_hash(candidate().password_hash, "YeniSifre123")
    assert not check_password_hash(candidate().password_hash, "EskiSifre123")
    assert new_code != old_code
    assert record.id == old_id
    assert record.is_used is False
    assert record.used_at is None
    assert record.code_hash != new_code
    assert check_password_hash(record.code_hash, new_code)
    assert not check_password_hash(record.code_hash, old_code)


def test_recovery_code_cannot_be_used_twice(reset_client):
    client, old_code = reset_client
    first = client.post("/forgot-password", data=reset_data(old_code))
    new_code = displayed_code(first)
    second = client.post(
        "/forgot-password",
        data=reset_data(old_code, new_password="BaskaSifre123",
                        confirm_password="BaskaSifre123"),
    )
    assert second.status_code == 200
    assert INVALID_RECOVERY_MESSAGE in second.get_data(as_text=True)
    assert check_password_hash(candidate().password_hash, "YeniSifre123")
    assert not check_password_hash(candidate().password_hash, "BaskaSifre123")
    assert check_password_hash(recovery_record().code_hash, new_code)


def test_wrong_recovery_code_is_rejected(reset_client):
    client, _ = reset_client
    old_hash = recovery_record().code_hash
    response = client.post(
        "/forgot-password", data=reset_data("gecersiz-kurtarma-kodu")
    )
    assert response.status_code == 200
    assert INVALID_RECOVERY_MESSAGE in response.get_data(as_text=True)
    assert check_password_hash(candidate().password_hash, "EskiSifre123")
    assert recovery_record().code_hash == old_hash


def test_unknown_email_is_rejected(reset_client):
    client, code = reset_client
    response = client.post(
        "/forgot-password", data=reset_data(code, email="yok@example.com")
    )
    assert response.status_code == 200
    assert INVALID_RECOVERY_MESSAGE in response.get_data(as_text=True)


def test_weak_new_password_is_rejected(reset_client):
    client, code = reset_client
    response = client.post(
        "/forgot-password",
        data=reset_data(code, new_password="Abc123", confirm_password="Abc123"),
    )
    assert response.status_code == 200
    assert "Şifre en az 8 karakter olmalıdır." in response.get_data(as_text=True)
    assert check_password_hash(candidate().password_hash, "EskiSifre123")


def test_password_confirmation_must_match(reset_client):
    client, code = reset_client
    response = client.post(
        "/forgot-password", data=reset_data(code, confirm_password="FarkliSifre123")
    )
    assert response.status_code == 200
    assert "Şifreler birbiriyle eşleşmiyor." in response.get_data(as_text=True)
    assert check_password_hash(candidate().password_hash, "EskiSifre123")


def test_hr_account_cannot_use_candidate_password_reset(reset_client):
    client, code = reset_client
    response = client.post(
        "/forgot-password", data=reset_data(code, email="ik@example.com")
    )
    assert response.status_code == 200
    assert INVALID_RECOVERY_MESSAGE in response.get_data(as_text=True)
    hr_user = db.session.execute(
        select(User).where(User.email == "ik@example.com")
    ).scalar_one()
    assert check_password_hash(hr_user.password_hash, "IkSifre123")


def test_new_recovery_code_can_reset_password_again(reset_client):
    client, first_code = reset_client
    second_code = displayed_code(client.post(
        "/forgot-password", data=reset_data(first_code)
    ))
    third_code = displayed_code(client.post(
        "/forgot-password",
        data=reset_data(second_code, new_password="UcuncuSifre123",
                        confirm_password="UcuncuSifre123"),
    ))
    assert third_code not in (first_code, second_code)
    assert check_password_hash(candidate().password_hash, "UcuncuSifre123")
    assert check_password_hash(recovery_record().code_hash, third_code)
    assert not check_password_hash(recovery_record().code_hash, second_code)


def test_reset_clears_current_session(reset_client):
    client, code = reset_client
    with client.session_transaction() as session:
        session["user_id"] = candidate().id
        session["role"] = "candidate"
    displayed_code(client.post("/forgot-password", data=reset_data(code)))
    with client.session_transaction() as session:
        assert "user_id" not in session
        assert "role" not in session
    response = client.get("/jobs")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_new_code_is_not_stored_in_session_or_url(reset_client):
    client, code = reset_client
    response = client.post("/forgot-password", data=reset_data(code))
    new_code = displayed_code(response)
    assert "Location" not in response.headers
    with client.session_transaction() as session:
        assert new_code not in repr(dict(session))
    assert new_code not in client.get("/forgot-password").get_data(as_text=True)


@pytest.mark.parametrize("successful", [True, False])
def test_reset_response_prevents_caching(reset_client, successful):
    client, code = reset_client
    response = client.post(
        "/forgot-password", data=reset_data(code if successful else "invalid-code")
    )
    assert response.status_code == 200
    if successful:
        displayed_code(response)
    else:
        assert INVALID_RECOVERY_MESSAGE in response.get_data(as_text=True)
    assert "no-store" in response.headers["Cache-Control"]
    assert response.headers["Pragma"] == "no-cache"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def test_failed_reset_does_not_echo_recovery_code(reset_client):
    client, _ = reset_client
    invalid_code = "invalid-secret-code-123456789"
    response = client.post("/forgot-password", data=reset_data(invalid_code))
    assert INVALID_RECOVERY_MESSAGE in response.get_data(as_text=True)
    assert invalid_code not in response.get_data(as_text=True)


def test_login_with_new_password_after_reset(reset_client):
    client, code = reset_client
    displayed_code(client.post("/forgot-password", data=reset_data(code)))
    response = client.post("/login", data={
        "role": "candidate", "email": "testaday@example.com",
        "password": "YeniSifre123",
    })
    assert response.status_code == 302
    with client.session_transaction() as session:
        assert session["user_id"] == candidate().id
        assert session["role"] == "candidate"