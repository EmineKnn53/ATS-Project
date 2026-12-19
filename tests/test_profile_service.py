"""Aday profil servisinin otomatik testleri."""

import pytest
from flask import Flask
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.security import check_password_hash, generate_password_hash

from extensions import db
from models import RecoveryCode, User
from services.auth_service import register_candidate
from services.profile_service import (
    ProfileError,
    change_candidate_password,
    get_candidate_profile,
    update_candidate_profile,
)


@pytest.fixture
def profile_data():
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
            user, code = register_candidate(
                first_name="Emine", last_name="Kenan",
                email="emine@example.com", password="Test12345",
            )
            other, _ = register_candidate(
                first_name="Fatma", last_name="Kenan",
                email="fatma@example.com", password="Other12345",
            )
            hr = User(first_name="Efsun", last_name="Test",
                      email="hr@example.com", role="hr",
                      password_hash=generate_password_hash("Hr123456"))
            db.session.add(hr)
            db.session.commit()
            yield user.id, other.id, hr.id, code
        finally:
            db.session.remove()
            db.drop_all()


def test_get_profile(profile_data):
    user = get_candidate_profile(profile_data[0])
    assert user.email == "emine@example.com"
    assert user.role == "candidate"


@pytest.mark.parametrize("invalid_id", [None, True, 0, -1, "1", 999999])
def test_invalid_account(profile_data, invalid_id):
    with pytest.raises(ProfileError):
        get_candidate_profile(invalid_id)


@pytest.mark.parametrize("operation", ["get", "update", "password"])
def test_hr_denied(profile_data, operation):
    hr_id = profile_data[2]
    with pytest.raises(ProfileError):
        if operation == "get":
            get_candidate_profile(hr_id)
        elif operation == "update":
            update_candidate_profile(hr_id, "Yeni", "Soyad")
        else:
            change_candidate_password(hr_id, "Hr123456", "New12345")
    hr = db.session.get(User, hr_id)
    assert hr.first_name == "Efsun"
    assert check_password_hash(hr.password_hash, "Hr123456")


def test_update_profile(profile_data):
    uid, other_id, _, _ = profile_data
    old_hash = db.session.get(User, uid).password_hash
    update_candidate_profile(uid, "  Yeni  ", "  Soyad  ")
    db.session.expire_all()
    user = db.session.get(User, uid)
    assert (user.first_name, user.last_name) == ("Yeni", "Soyad")
    assert user.email == "emine@example.com"
    assert user.role == "candidate"
    assert user.password_hash == old_hash
    assert db.session.get(User, other_id).first_name == "Fatma"


@pytest.mark.parametrize("first,last", [
    ("", "Kenan"), ("  ", "Kenan"), ("A", "Kenan"),
    ("A" * 101, "Kenan"), (None, "Kenan"), (123, "Kenan"),
    ("Emine", ""), ("Emine", "  "), ("Emine", "A"),
    ("Emine", "A" * 101), ("Emine", None), ("Emine", 123),
])
def test_invalid_names(profile_data, first, last):
    uid = profile_data[0]
    with pytest.raises(ProfileError):
        update_candidate_profile(uid, first, last)
    db.session.expire_all()
    user = db.session.get(User, uid)
    assert (user.first_name, user.last_name) == ("Emine", "Kenan")


@pytest.mark.parametrize("length", [2, 100])
def test_name_boundaries(profile_data, length):
    user = update_candidate_profile(profile_data[0], "A" * length,
                                    "B" * length)
    assert len(user.first_name) == len(user.last_name) == length


def test_password_change(profile_data):
    uid, other_id, _, code = profile_data
    recovery = db.session.query(RecoveryCode).filter_by(user_id=uid).one()
    old_code_hash = recovery.code_hash
    change_candidate_password(uid, "Test12345", "New12345")
    db.session.expire_all()
    user = db.session.get(User, uid)
    assert user.password_hash != "New12345"
    assert check_password_hash(user.password_hash, "New12345")
    assert not check_password_hash(user.password_hash, "Test12345")
    assert user.email == "emine@example.com"
    assert user.role == "candidate"
    assert user.first_name == "Emine"
    assert recovery.code_hash == old_code_hash
    assert check_password_hash(recovery.code_hash, code)
    assert recovery.is_used is False
    assert recovery.used_at is None
    assert check_password_hash(db.session.get(User, other_id).password_hash,
                               "Other12345")


@pytest.mark.parametrize("current", ["Wrong123", "", "  ", None, 123])
def test_invalid_current_password(profile_data, current):
    uid = profile_data[0]
    with pytest.raises(ProfileError):
        change_candidate_password(uid, current, "New12345")
    assert check_password_hash(db.session.get(User, uid).password_hash,
                               "Test12345")


@pytest.mark.parametrize("new", ["", "A123456", "abcdefgh", "12345678",
                                  None, 12345678, "        "])
def test_invalid_new_password(profile_data, new):
    uid = profile_data[0]
    with pytest.raises(ProfileError):
        change_candidate_password(uid, "Test12345", new)
    assert check_password_hash(db.session.get(User, uid).password_hash,
                               "Test12345")


@pytest.mark.parametrize("operation", ["update", "password"])
def test_commit_failure_rolls_back(profile_data, monkeypatch, operation):
    uid = profile_data[0]

    def fail_commit():
        raise SQLAlchemyError("Simulated commit failure")

    with monkeypatch.context() as patch:
        patch.setattr(db.session, "commit", fail_commit)
        with pytest.raises(ProfileError):
            if operation == "update":
                update_candidate_profile(uid, "Yeni", "Soyad")
            else:
                change_candidate_password(uid, "Test12345", "New12345")
    db.session.expire_all()
    user = db.session.get(User, uid)
    assert (user.first_name, user.last_name) == ("Emine", "Kenan")
    assert check_password_hash(user.password_hash, "Test12345")