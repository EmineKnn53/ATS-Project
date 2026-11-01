"""ESE ATS aday giriş doğrulama servisi."""

from sqlalchemy import select
from werkzeug.security import check_password_hash

from extensions import db
from models import User


class LoginError(Exception):
    """Aday giriş işlemi başarısız olduğunda oluşan hata."""


def authenticate_candidate(email, password):
    """Adayın e-posta ve şifresini doğrular.

    Args:
        email: Adayın e-posta adresi.
        password: Adayın düz metin şifresi.

    Returns:
        User: Doğrulanan aday.

    Raises:
        LoginError: Giriş bilgileri geçersizse.
    """
    error_message = "E-posta veya şifre hatalı."

    if not isinstance(email, str) or not isinstance(password, str):
        raise LoginError(error_message)

    normalized_email = email.strip().lower()

    if not normalized_email or not password:
        raise LoginError(error_message)

    user = db.session.execute(
        select(User).where(User.email == normalized_email)
    ).scalar_one_or_none()

    if user is None:
        raise LoginError(error_message)

    if user.role != "candidate":
        raise LoginError(error_message)

    if not check_password_hash(user.password_hash, password):
        raise LoginError(error_message)

    return user
