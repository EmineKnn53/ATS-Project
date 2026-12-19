"""ESE ATS aday hesapları için tek kullanımlık şifre kurtarma servisi."""

import secrets

from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models import RecoveryCode, User


class PasswordResetError(Exception):
    """Şifre kurtarma işlemi tamamlanamadığında oluşan hata."""


INVALID_RECOVERY_MESSAGE = (
    "E-posta veya kurtarma kodu hatalı ya da kod daha önce kullanılmış."
)


def reset_candidate_password(email, recovery_code, new_password):
    """Şifreyi değiştirir ve tek kullanımlık kurtarma kodunu yeniler.

    Şifre ve yeni kodun hash değerleri aynı transaction içinde kaydedilir.
    Başarılı işlemde kullanıcı ve yeni kurtarma kodu döndürülür.

    Raises:
        PasswordResetError: Bilgiler geçersizse veya işlem başarısızsa.
    """
    if not isinstance(email, str) or not isinstance(recovery_code, str):
        raise PasswordResetError(INVALID_RECOVERY_MESSAGE)

    if not isinstance(new_password, str):
        raise PasswordResetError("Geçerli bir yeni şifre giriniz.")

    normalized_email = email.strip().lower()
    recovery_code = recovery_code.strip()

    if not normalized_email or not recovery_code:
        raise PasswordResetError(INVALID_RECOVERY_MESSAGE)

    if (
        len(new_password) < 8
        or not any("a" <= char.lower() <= "z" for char in new_password)
        or not any("0" <= char <= "9" for char in new_password)
    ):
        raise PasswordResetError(
            "Şifre en az 8 karakter, bir harf ve bir rakam içermelidir."
        )

    try:
        user = db.session.execute(
            select(User).where(
                User.email == normalized_email,
                User.role == "candidate",
            )
        ).scalar_one_or_none()

        if user is None:
            raise PasswordResetError(INVALID_RECOVERY_MESSAGE)

        recovery_record = db.session.execute(
            select(RecoveryCode).where(RecoveryCode.user_id == user.id)
        ).scalar_one_or_none()

        if (
            recovery_record is None
            or recovery_record.is_used
            or recovery_record.used_at is not None
            or not check_password_hash(recovery_record.code_hash, recovery_code)
        ):
            raise PasswordResetError(INVALID_RECOVERY_MESSAGE)

        old_code_hash = recovery_record.code_hash
        new_recovery_code = secrets.token_urlsafe(24)
        while new_recovery_code == recovery_code:
            new_recovery_code = secrets.token_urlsafe(24)

        new_code_hash = generate_password_hash(new_recovery_code)
        new_password_hash = generate_password_hash(new_password)

        # Eski hash de karşılaştırılır; eş zamanlı ikinci istek kodu yenileyemez.
        result = db.session.execute(
            update(RecoveryCode)
            .where(
                RecoveryCode.id == recovery_record.id,
                RecoveryCode.code_hash == old_code_hash,
                RecoveryCode.is_used.is_(False),
                RecoveryCode.used_at.is_(None),
            )
            .values(
                code_hash=new_code_hash,
                is_used=False,
                used_at=None,
            )
        )

        if result.rowcount != 1:
            raise PasswordResetError(INVALID_RECOVERY_MESSAGE)

        user.password_hash = new_password_hash
        db.session.commit()

    except SQLAlchemyError as exc:
        db.session.rollback()
        raise PasswordResetError(
            "Şifre sıfırlama işlemi tamamlanamadı. Lütfen tekrar deneyiniz."
        ) from exc

    except Exception:
        db.session.rollback()
        raise

    return user, new_recovery_code