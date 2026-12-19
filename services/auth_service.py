"""ESE ATS kullanıcı kayıt ve kimlik doğrulama servisleri."""

import secrets

from email_validator import EmailNotValidError, validate_email
from sqlalchemy.exc import IntegrityError
from werkzeug.security import generate_password_hash

from extensions import db
from models import RecoveryCode, User


class RegistrationError(Exception):
    """Aday kaydı sırasında oluşan hatalar."""


def register_candidate(first_name, last_name, email, password):
    """Yeni aday oluşturur ve tek kullanımlık kurtarma kodu üretir.

    Returns:
        tuple: Kaydedilen kullanıcı ve düz metin kurtarma kodu.

    Raises:
        RegistrationError: Kayıt işlemi gerçekleştirilemezse.
    """
    if not all(isinstance(value, str) for value in (
        first_name, last_name, email, password
    )):
        raise RegistrationError("Geçerli kayıt bilgileri giriniz.")

    first_name = first_name.strip()
    last_name = last_name.strip()
    email = email.strip().lower()

    if not 2 <= len(first_name) <= 100:
        raise RegistrationError("Ad 2 ile 100 karakter arasında olmalıdır.")

    if not 2 <= len(last_name) <= 100:
        raise RegistrationError("Soyad 2 ile 100 karakter arasında olmalıdır.")

    if not email or len(email) > 254:
        raise RegistrationError("Geçerli bir e-posta adresi giriniz.")

    try:
        validate_email(email, check_deliverability=False)
    except EmailNotValidError as exc:
        raise RegistrationError(
            "Geçerli bir e-posta adresi giriniz."
        ) from exc

    if (
        len(password) < 8
        or not any(char in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
                   for char in password)
        or not any("0" <= char <= "9" for char in password)
    ):
        raise RegistrationError(
            "Şifre en az 8 karakter, bir harf ve bir rakam içermelidir."
        )

    existing_user = db.session.query(User).filter_by(email=email).first()

    if existing_user is not None:
        raise RegistrationError("Bu e-posta adresi zaten kullanılıyor.")

    password_hash = generate_password_hash(password)
    recovery_code = secrets.token_urlsafe(24)
    recovery_code_hash = generate_password_hash(recovery_code)

    try:
        user = User(
            first_name=first_name,
            last_name=last_name,
            email=email,
            password_hash=password_hash,
            role="candidate",
        )

        db.session.add(user)
        db.session.flush()

        recovery_record = RecoveryCode(
            user_id=user.id,
            code_hash=recovery_code_hash,
            is_used=False,
        )

        db.session.add(recovery_record)
        db.session.commit()

    except IntegrityError as exc:
        db.session.rollback()
        raise RegistrationError(
            "Kayıt gerçekleştirilemedi. Bilgilerinizi kontrol ediniz."
        ) from exc

    except Exception:
        db.session.rollback()
        raise

    return user, recovery_code