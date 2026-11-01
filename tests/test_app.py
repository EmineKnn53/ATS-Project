"""Flask uygulamasının temel testleri."""

from sqlalchemy import text

from app import create_app
from extensions import db

# ============================================================
# 1. ANA SAYFA TESTİ
# ============================================================


def test_home_page():
    """Ana sayfanın başarıyla açıldığını doğrular."""

    app = create_app()
    app.config["TESTING"] = True

    client = app.test_client()
    response = client.get("/")

    assert response.status_code == 200
    assert "ESE ATS" in response.get_data(as_text=True)


# ============================================================
# 2. SQLITE FOREIGN KEY TESTİ
# ============================================================


def test_sqlite_foreign_keys_enabled():
    """SQLite yabancı anahtar denetiminin açık olduğunu doğrular."""

    app = create_app()
    app.config["TESTING"] = True

    with app.app_context():
        result = db.session.execute(text("PRAGMA foreign_keys")).scalar()

    assert result == 1


# ============================================================
# 3. ADAY KAYIT SAYFASI TESTİ
# ============================================================


def test_register_page():
    """Aday kayıt sayfasının başarıyla açıldığını doğrular."""

    app = create_app()
    app.config["TESTING"] = True

    client = app.test_client()
    response = client.get("/register")

    assert response.status_code == 200
    assert "Aday Kaydı" in response.get_data(as_text=True)
