"""ESE ATS aday hesapları için tek kullanımlık şifre kurtarma servisi."""

from sqlalchemy import func, select, update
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
    """Adayın tek kullanımlık kurtarma koduyla şifresini değiştirir.

    Başarılı işlemde şifre hash'i güncellenir, kurtarma kodu kullanılmış
    olarak işaretlenir ve kullanım zamanı kaydedilir. Tüm güncellemeler
    tek veritabanı işlemi (transaction) içinde gerçekleştirilir.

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

    # Form doğrulamasına ek olarak servis katmanında da şifre kuralını uygula.
    if (
        len(new_password) < 8
        or not any("a" <= char.lower() <= "z" for char in new_password)
        or not any("0" <= char <= "9" for char in new_password)
    ):
        raise PasswordResetError(
            "Şifre en az 8 karakter, bir harf ve bir rakam içermelidir."
        )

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

    try:
        # Koşullu UPDATE, aynı kodun eş zamanlı iki istekte kullanılmasını önler.
        result = db.session.execute(
            update(RecoveryCode)
            .where(
                RecoveryCode.id == recovery_record.id,
                RecoveryCode.is_used.is_(False),
                RecoveryCode.used_at.is_(None),
            )
            .values(
                is_used=True,
                used_at=func.current_timestamp(),
            )
        )

        if result.rowcount != 1:
            db.session.rollback()
            raise PasswordResetError(INVALID_RECOVERY_MESSAGE)

        user.password_hash = generate_password_hash(new_password)
        db.session.commit()

    except SQLAlchemyError as exc:
        db.session.rollback()
        raise PasswordResetError(
            "Şifre sıfırlama işlemi tamamlanamadı. Lütfen tekrar deneyiniz."
        ) from exc

    except Exception:
        db.session.rollback()
        raise

    return user