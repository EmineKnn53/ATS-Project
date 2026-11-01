"""ESE ATS kullanıcı kayıt ve kimlik doğrulama servisleri."""

import secrets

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

    first_name = first_name.strip()
    last_name = last_name.strip()
    email = email.strip().lower()

    # Aynı e-posta adresinin daha önce kullanılıp
    # kullanılmadığını kontrol et.
    existing_user = db.session.query(User).filter_by(email=email).first()

    if existing_user is not None:
        raise RegistrationError("Bu e-posta adresi zaten kullanılıyor.")

    # Şifreyi düz metin olarak saklama.
    password_hash = generate_password_hash(password)

    # Güvenli ve rastgele kurtarma kodu oluştur.
    recovery_code = secrets.token_urlsafe(24)

    # Kurtarma kodunun yalnızca hash değerini sakla.
    recovery_code_hash = generate_password_hash(recovery_code)

    try:
        # Aday hesabını oluştur.
        user = User(
            first_name=first_name,
            last_name=last_name,
            email=email,
            password_hash=password_hash,
            role="candidate",
        )

        db.session.add(user)

        # Kullanıcı ID'sini al.
        db.session.flush()

        # Kullanıcıya ait kurtarma kodunu oluştur.
        recovery_record = RecoveryCode(
            user_id=user.id,
            code_hash=recovery_code_hash,
            is_used=False,
        )

        db.session.add(recovery_record)

        # İki kaydı tek işlemde veritabanına yaz.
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
