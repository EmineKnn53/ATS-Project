"""Aday kayıt servisinin otomatik güvenlik testleri."""

import pytest
from flask import Flask
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models import RecoveryCode, User
from services.auth_service import RegistrationError, register_candidate


@pytest.fixture
def auth_app():
    """Her test için bağımsız geçici veritabanı hazırlar."""
    app = Flask(__name__)
    app.config.update(
        TESTING=True,
        SQLALCHEMY_DATABASE_URI="sqlite:///:memory:",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )
    db.init_app(app)
    with app.app_context():
        db.create_all()
        try:
            yield app
        finally:
            db.session.remove()
            db.drop_all()


def register(**changes):
    """Geçerli kayıt verilerini isteğe göre değiştirir."""
    data = dict(first_name="Emine", last_name="Kenan",
                email="emine@example.com", password="Test12345")
    data.update(changes)
    return register_candidate(**data)


def assert_counts(users, codes):
    assert db.session.query(User).count() == users
    assert db.session.query(RecoveryCode).count() == codes


def test_register_candidate_success(auth_app):
    user, code = register()
    assert user.id is not None
    assert user.first_name == "Emine"
    assert user.last_name == "Kenan"
    assert user.email == "emine@example.com"
    assert user.role == "candidate"
    assert user.password_hash != "Test12345"
    assert check_password_hash(user.password_hash, "Test12345")
    recovery = db.session.query(RecoveryCode).filter_by(user_id=user.id).one()
    assert recovery.code_hash != code
    assert check_password_hash(recovery.code_hash, code)
    assert recovery.is_used is False
    assert recovery.used_at is None
    assert_counts(1, 1)


def test_register_candidate_duplicate_email(auth_app):
    register()
    with pytest.raises(RegistrationError):
        register(first_name="Esra", last_name="Gönenen",
                 email="EMINE@example.com", password="Test67890")
    assert_counts(1, 1)


def test_registration_normalization(auth_app):
    user, _ = register(first_name="  Emine  ", last_name=" Kenan ",
                       email=" EMINE@EXAMPLE.COM ")
    assert (user.first_name, user.last_name, user.email) == (
        "Emine", "Kenan", "emine@example.com")
    assert_counts(1, 1)


@pytest.mark.parametrize("field,value", [
    ("first_name", ""), ("first_name", " A "),
    ("first_name", "A" * 101), ("last_name", ""),
    ("last_name", " B "), ("last_name", "B" * 101),
    ("email", ""), ("email", "invalid-email"),
    ("email", "a" * 250 + "@example.com"),
    ("password", "Abc123"), ("password", "abcdefgh"),
    ("password", "12345678"), ("password", "        "),
    ("first_name", None), ("last_name", 123),
    ("email", None), ("password", 12345678),
])
def test_invalid_registration_leaves_no_records(auth_app, field, value):
    with pytest.raises(RegistrationError):
        register(**{field: value})
    assert_counts(0, 0)


@pytest.mark.parametrize("length", [2, 100])
def test_name_length_boundaries(auth_app, length):
    user, _ = register(first_name="A" * length, last_name="B" * length)
    assert len(user.first_name) == length
    assert len(user.last_name) == length
    assert_counts(1, 1)


def test_minimum_password_length(auth_app):
    user, _ = register(password="Abc12345")
    assert check_password_hash(user.password_hash, "Abc12345")


def test_hr_email_cannot_be_registered(auth_app):
    hr = User(first_name="Test", last_name="Yetkili", role="hr",
              email="ik@example.com",
              password_hash=generate_password_hash("HrGuvenli123"))
    db.session.add(hr)
    db.session.commit()
    with pytest.raises(RegistrationError):
        register(email=" IK@EXAMPLE.COM ")
    assert_counts(1, 0)
    assert hr.role == "hr"
    assert check_password_hash(hr.password_hash, "HrGuvenli123")


def test_distinct_recovery_codes(auth_app):
    first, code1 = register()
    second, code2 = register(email="esra@example.com")
    assert code1 != code2
    assert first.id != second.id
    for user, own, other in [(first, code1, code2), (second, code2, code1)]:
        record = db.session.query(RecoveryCode).filter_by(user_id=user.id).one()
        assert check_password_hash(record.code_hash, own)
        assert not check_password_hash(record.code_hash, other)
    assert_counts(2, 2)


def test_registration_rolls_back_on_commit_failure(auth_app, monkeypatch):
    def fail_commit():
        raise IntegrityError("simulated commit", {}, Exception("test failure"))

    with monkeypatch.context() as patch:
        patch.setattr(db.session, "commit", fail_commit)
        with pytest.raises(RegistrationError):
            register()
    assert_counts(0, 0)
    register()
    assert_counts(1, 1)