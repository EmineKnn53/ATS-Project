"""ATS veritabanı modellerinin testleri."""

from sqlalchemy import create_engine, inspect

import models  # noqa: F401
from extensions import db

# ============================================================
# 1. VERİTABANI TABLOLARI TESTİ
# ============================================================


def test_all_database_tables():
    """Yedi veritabanı tablosunun oluşturulduğunu doğrular."""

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
    }

    for table_name, expected_keys in expected_foreign_keys.items():

        foreign_keys = inspector.get_foreign_keys(table_name)

        actual_keys = {
            (fk["constrained_columns"][0], fk["referred_table"]) for fk in foreign_keys
        }

        assert actual_keys == expected_keys

    engine.dispose()
