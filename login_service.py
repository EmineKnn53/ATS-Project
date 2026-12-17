"""ESE ATS kullanıcı giriş doğrulama servisi."""

from sqlalchemy import select
from werkzeug.security import check_password_hash

from extensions import db
from models import User


class LoginError(Exception):
    """Kullanıcı giriş işlemi başarısız olduğunda oluşan hata."""


VALID_LOGIN_ROLES = {"candidate", "hr"}

LOGIN_ERROR_MESSAGE = "E-posta veya şifre hatalı."

HR_ROLE_ERROR_MESSAGE = (
    "Bu hesap İK Yetkilisi hesabıdır. "
    "Lütfen İK Yetkilisi sekmesinden giriş yapın."
)

CANDIDATE_ROLE_ERROR_MESSAGE = (
    "Bu hesap aday hesabıdır. "
    "Lütfen Aday sekmesinden giriş yapın."
)


def authenticate_user(email, password, role):
    """Kullanıcının e-posta, şifre ve rol bilgilerini doğrular.

    Rol uyumsuzluğu yalnızca şifre doğrulandıktan sonra bildirilir.

    Args:
        email: Kullanıcının e-posta adresi.
        password: Kullanıcının düz metin şifresi.
        role: Seçilen kullanıcı rolü.

    Returns:
        User: Doğrulanmış kullanıcı.

    Raises:
        LoginError: Giriş bilgileri veya seçilen rol geçersizse.
    """
    if not isinstance(email, str):
        raise LoginError(LOGIN_ERROR_MESSAGE)

    if not isinstance(password, str):
        raise LoginError(LOGIN_ERROR_MESSAGE)

    if not isinstance(role, str):
        raise LoginError(LOGIN_ERROR_MESSAGE)

    normalized_email = email.strip().lower()

    if not normalized_email or not password:
        raise LoginError(LOGIN_ERROR_MESSAGE)

    if role not in VALID_LOGIN_ROLES:
        raise LoginError(LOGIN_ERROR_MESSAGE)

    user = db.session.execute(
        select(User).where(User.email == normalized_email)
    ).scalar_one_or_none()

    if user is None:
        raise LoginError(LOGIN_ERROR_MESSAGE)

    # Önce şifreyi kontrol et: yanlış şifreyle hesap rolü açıklanmaz.
    if not check_password_hash(user.password_hash, password):
        raise LoginError(LOGIN_ERROR_MESSAGE)

    if user.role != role:
        if user.role == "hr" and role == "candidate":
            raise LoginError(HR_ROLE_ERROR_MESSAGE)

        if user.role == "candidate" and role == "hr":
            raise LoginError(CANDIDATE_ROLE_ERROR_MESSAGE)

        raise LoginError(LOGIN_ERROR_MESSAGE)

    return user


def authenticate_candidate(email, password):
    """Aday hesabının giriş bilgilerini doğrular."""
    return authenticate_user(
        email=email,
        password=password,
        role="candidate",
    )


def authenticate_hr(email, password):
    """İK yetkilisinin giriş bilgilerini doğrular."""
    return authenticate_user(
        email=email,
        password=password,
        role="hr",
    )