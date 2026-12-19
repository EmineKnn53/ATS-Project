"""ESE ATS aday profil yönetimi servisleri."""

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models import User


class ProfileError(Exception):
    """Aday profil işlemlerinde oluşan hatalar."""


def _get_candidate(candidate_id, *, lock=False):
    """Geçerli aday hesabını getirir."""
    if type(candidate_id) is not int or candidate_id <= 0:
        raise ProfileError("Geçersiz aday hesabı.")

    statement = select(User).where(
        User.id == candidate_id, User.role == "candidate"
    )
    if lock:
        statement = statement.with_for_update().execution_options(
            populate_existing=True
        )
    user = db.session.execute(statement).scalar_one_or_none()
    if user is None:
        raise ProfileError("Aday hesabı bulunamadı.")
    return user


def get_candidate_profile(candidate_id):
    """Adayın mevcut profilini getirir."""
    return _get_candidate(candidate_id)


def update_candidate_profile(candidate_id, first_name, last_name):
    """Yalnızca adayın ad ve soyad bilgilerini günceller."""
    if not isinstance(first_name, str) or not isinstance(last_name, str):
        raise ProfileError("Geçerli ad ve soyad bilgileri giriniz.")

    first_name = first_name.strip()
    last_name = last_name.strip()
    if not 2 <= len(first_name) <= 100:
        raise ProfileError("Ad 2 ile 100 karakter arasında olmalıdır.")
    if not 2 <= len(last_name) <= 100:
        raise ProfileError("Soyad 2 ile 100 karakter arasında olmalıdır.")

    try:
        user = _get_candidate(candidate_id, lock=True)
        user.first_name = first_name
        user.last_name = last_name
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise ProfileError("Profil bilgileri güncellenemedi.") from exc
    except Exception:
        db.session.rollback()
        raise
    return user


def change_candidate_password(candidate_id, current_password, new_password):
    """Mevcut şifreyi doğrular ve yeni şifrenin hash değerini kaydeder."""
    if not isinstance(current_password, str) or not current_password.strip():
        raise ProfileError("Mevcut şifrenizi giriniz.")
    if not isinstance(new_password, str) or (
        len(new_password) < 8
        or not any(c in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
                   for c in new_password)
        or not any("0" <= c <= "9" for c in new_password)
    ):
        raise ProfileError(
            "Şifre en az 8 karakter, bir harf ve bir rakam içermelidir."
        )

    try:
        user = _get_candidate(candidate_id, lock=True)
        if not check_password_hash(user.password_hash, current_password):
            raise ProfileError("Mevcut şifreniz hatalı.")
        user.password_hash = generate_password_hash(new_password)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise ProfileError("Şifre güncellenemedi.") from exc
    except Exception:
        db.session.rollback()
        raise
    return user