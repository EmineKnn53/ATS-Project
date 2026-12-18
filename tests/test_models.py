"""ATS veritabanı modellerinin testleri."""

import pytest
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

import models  # noqa: F401
from app import app
from extensions import db

# ============================================================
# 1. VERİTABANI TABLOLARI TESTİ
# ============================================================


def test_all_database_tables():
    """Sekiz veritabanı tablosunun oluşturulduğunu doğrular."""

    engine = create_engine("sqlite:///:memory:")

    db.metadata.create_all(engine)

    inspector = inspect(engine)

    actual_tables = set(inspector.get_table_names())

    expected_tables = {
        "users",
        "recovery_codes",
        "job_postings",
        "applications",
        "interviews",
        "application_status_history",
        "job_status_history",
        "job_edit_history",
    }

    assert actual_tables == expected_tables

    engine.dispose()


# ============================================================
# 2. FOREIGN KEY İLİŞKİLERİ TESTİ
# ============================================================


def test_database_foreign_keys():
    """Veritabanındaki yabancı anahtar ilişkilerini doğrular."""

    engine = create_engine("sqlite:///:memory:")

    db.metadata.create_all(engine)

    inspector = inspect(engine)

    expected_foreign_keys = {
        "recovery_codes": {
            ("user_id", "users"),
        },
        "job_postings": {
            ("created_by", "users"),
        },
        "applications": {
            ("candidate_id", "users"),
            ("job_posting_id", "job_postings"),
        },
        "interviews": {
            ("application_id", "applications"),
            ("created_by", "users"),
        },
        "application_status_history": {
            ("application_id", "applications"),
            ("changed_by", "users"),
        },
        "job_status_history": {
            ("job_posting_id", "job_postings"),
            ("changed_by", "users"),
        },
        "job_edit_history": {
            ("job_posting_id", "job_postings"),
            ("changed_by", "users"),
        },
    }

    for table_name, expected_keys in expected_foreign_keys.items():
        foreign_keys = inspector.get_foreign_keys(table_name)

        actual_keys = {
            (fk["constrained_columns"][0], fk["referred_table"])
            for fk in foreign_keys
        }

        assert actual_keys == expected_keys

    engine.dispose()


# ============================================================
# 3. KULLANICI E-POSTA KISITLARI TESTİ
# ============================================================


def test_user_email_constraints():
    """E-posta benzersizliğini ve normalleştirme kuralını doğrular."""

    engine = create_engine("sqlite:///:memory:")
    db.metadata.create_all(engine)

    insert_user = text(
        """
        INSERT INTO users
        (first_name, last_name, email, password_hash, role)
        VALUES
        (:first_name, :last_name, :email, :password_hash, :role)
        """
    )

    def user_data(email):
        return {
            "first_name": "Test",
            "last_name": "User",
            "email": email,
            "password_hash": "test_hash",
            "role": "candidate",
        }

    # Geçerli e-posta ile kullanıcı oluşturulur.
    with engine.begin() as connection:
        connection.execute(
            insert_user,
            user_data("test@example.com"),
        )

    # Aynı e-posta büyük harfle yazılsa bile kabul edilmemelidir.
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            insert_user,
            user_data("TEST@example.com"),
        )

    # Farklı fakat büyük harf içeren e-posta reddedilmelidir.
    with pytest.raises(IntegrityError), engine.begin() as connection:
        connection.execute(
            insert_user,
            user_data("other@EXAMPLE.com"),
        )

    engine.dispose()


# ============================================================
# 4. FOREIGN KEY KISITI UYGULAMA TESTİ
# ============================================================


def test_foreign_key_rejects_invalid_user():
    """Var olmayan kullanıcıya bağlı kayıt eklenmesini engeller."""

    engine = create_engine("sqlite:///:memory:")

    db.metadata.create_all(engine)

    with app.app_context():
        with engine.connect() as connection:
            foreign_keys_enabled = connection.execute(
                text("PRAGMA foreign_keys")
            ).scalar()

        assert foreign_keys_enabled == 1

        with pytest.raises(IntegrityError), engine.begin() as connection:
            connection.execute(
                text(
                    """
                    INSERT INTO recovery_codes
                    (user_id, code_hash, is_used)
                    VALUES (999, 'test_hash', 0)
                    """
                )
            )

    engine.dispose()