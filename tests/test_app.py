"""Flask uygulamasının temel ve kayıt işlemi testleri."""

from uuid import uuid4

from sqlalchemy import select, text
from werkzeug.security import check_password_hash

from app import create_app
from extensions import db
from models import RecoveryCode, User


def create_test_app():
    """Bellek içi SQLite kullanan test uygulaması oluşturur."""
    return create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )


def test_home_page():
    """Ana sayfanın başarıyla açıldığını doğrular."""
    app = create_test_app()
    client = app.test_client()

    response = client.get("/")

    assert response.status_code == 200
    assert "ESE ATS" in response.get_data(as_text=True)


def test_sqlite_foreign_keys_enabled():
    """SQLite yabancı anahtar denetiminin açık olduğunu doğrular."""
    app = create_test_app()

    with app.app_context():
        foreign_keys = db.session.execute(text("PRAGMA foreign_keys")).scalar()

        assert foreign_keys == 1


def test_register_page():
    """Aday kayıt sayfasının başarıyla açıldığını doğrular."""
    app = create_test_app()
    client = app.test_client()

    response = client.get("/register")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    assert "Aday Kaydı" in html
    assert "email" in html
    assert "password" in html


def test_candidate_registration_post():
    """Aday kaydının kullanıcı ve kurtarma kodu oluşturduğunu doğrular."""
    app = create_test_app()

    with app.app_context():
        db.create_all()

        client = app.test_client()

        email = f"aday-{uuid4().hex}@example.com"
        password = "Guvenli123"

        response = client.post(
            "/register",
            data={
                "first_name": "Test",
                "last_name": "Aday",
                "email": email,
                "password": password,
                "confirm_password": password,
            },
        )

        assert response.status_code == 201

        user = db.session.execute(select(User).where(User.email == email)).scalar_one()

        assert user.first_name == "Test"
        assert user.last_name == "Aday"
        assert user.role == "candidate"

        # Şifre düz metin olarak saklanmamalıdır.
        assert user.password_hash != password
        assert check_password_hash(user.password_hash, password)

        # Kullanıcı için bir kurtarma kodu oluşturulmalıdır.
        recovery_codes = (
            db.session.execute(
                select(RecoveryCode).where(RecoveryCode.user_id == user.id)
            )
            .scalars()
            .all()
        )

        assert len(recovery_codes) == 1
        assert recovery_codes[0].code_hash
