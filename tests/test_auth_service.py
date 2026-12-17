"""Aday kayıt servisinin otomatik testleri."""

import pytest
from flask import Flask
from werkzeug.security import check_password_hash

from services.auth_service import RegistrationError, register_candidate
from extensions import db
from models import RecoveryCode, User

# ============================================================
# 1. BAŞARILI ADAY KAYDI TESTİ
# ============================================================


def test_register_candidate_success():
    """Adayın ve kurtarma kodunun güvenli kaydedildiğini doğrular."""

    app = Flask(__name__)

    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)

    with app.app_context():
        db.create_all()

        user, recovery_code = register_candidate(
            first_name="Emine",
            last_name="Kenan",
            email="emine@example.com",
            password="Test12345",
        )

        # Kullanıcı bilgilerini doğrula.
        assert user.id is not None
        assert user.first_name == "Emine"
        assert user.last_name == "Kenan"
        assert user.email == "emine@example.com"
        assert user.role == "candidate"

        # Şifrenin düz metin saklanmadığını doğrula.
        assert user.password_hash != "Test12345"

        assert check_password_hash(
            user.password_hash,
            "Test12345",
        )

        # Kurtarma kodunu veritabanından al.
        recovery = db.session.query(RecoveryCode).filter_by(user_id=user.id).one()

        # Kurtarma kodunun düz metin saklanmadığını doğrula.
        assert recovery.code_hash != recovery_code

        assert check_password_hash(
            recovery.code_hash,
            recovery_code,
        )

        assert recovery.is_used is False

        # Veritabanındaki kayıt sayılarını kontrol et.
        assert db.session.query(User).count() == 1
        assert db.session.query(RecoveryCode).count() == 1


# ============================================================
# 2. AYNI E-POSTAYLA İKİNCİ KAYIT TESTİ
# ============================================================


def test_register_candidate_duplicate_email():
    """Aynı e-postayla ikinci aday kaydını engeller."""

    app = Flask(__name__)

    app.config["TESTING"] = True
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)

    with app.app_context():
        db.create_all()

        # İlk aday kaydı başarılı olmalıdır.
        register_candidate(
            first_name="Emine",
            last_name="Kenan",
            email="emine@example.com",
            password="Test12345",
        )

        # Aynı e-postayla ikinci kayıt reddedilmelidir.
        with pytest.raises(RegistrationError):
            register_candidate(
                first_name="Esra",
                last_name="Gönenen",
                email="EMINE@example.com",
                password="Test67890",
            )

        # İkinci kayıt başarısız olduğu için
        # yalnızca ilk kullanıcı bulunmalıdır.
        assert db.session.query(User).count() == 1
        assert db.session.query(RecoveryCode).count() == 1
