"""ATS kayıt formunun doğrulama testleri."""

import pytest

from app import create_app
from forms import RegistrationForm

# ============================================================
# 1. GEÇERLİ KAYIT BİLGİLERİ TESTİ
# ============================================================


def test_registration_form_valid_data():
    """Geçerli aday kayıt bilgilerinin kabul edildiğini doğrular."""

    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "SECRET_KEY": "test-secret-key",
            "WTF_CSRF_ENABLED": False,
        }
    )

    with app.test_request_context():
        form = RegistrationForm(
            data={
                "first_name": "Emine",
                "last_name": "Kenan",
                "email": "emine@example.com",
                "password": "Test12345",
                "confirm_password": "Test12345",
            }
        )

        assert form.validate(), form.errors


# ============================================================
# 2. HATALI KAYIT BİLGİLERİ TESTLERİ
# ============================================================


@pytest.mark.parametrize(
    "invalid_data",
    [
        # Ad boş bırakılamaz.
        {"first_name": ""},
        # Soyad boş bırakılamaz.
        {"last_name": ""},
        # E-posta geçerli biçimde olmalıdır.
        {"email": "gecersiz-email"},
        # Şifre yalnızca rakamlardan oluşamaz.
        {
            "password": "12345678",
            "confirm_password": "12345678",
        },
        # Şifre yalnızca harflerden oluşamaz.
        {
            "password": "abcdefgh",
            "confirm_password": "abcdefgh",
        },
        # Şifre ve şifre tekrarı eşleşmelidir.
        {"confirm_password": "Farkli123"},
    ],
)
def test_registration_form_invalid_data(invalid_data):
    """Hatalı kayıt bilgilerinin reddedildiğini doğrular."""

    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "SECRET_KEY": "test-secret-key",
            "WTF_CSRF_ENABLED": False,
        }
    )

    valid_data = {
        "first_name": "Emine",
        "last_name": "Kenan",
        "email": "emine@example.com",
        "password": "Test12345",
        "confirm_password": "Test12345",
    }

    valid_data.update(invalid_data)

    with app.test_request_context():
        form = RegistrationForm(data=valid_data)

        assert not form.validate()
        assert form.errors