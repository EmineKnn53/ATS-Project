"""ATS veritabanı tablolarını ve başlangıç İK hesaplarını oluşturur."""

from getpass import getpass

from werkzeug.security import generate_password_hash

from app import create_app
from extensions import db
from models import User


HR_EMPLOYEES = (
    ("Emine", "Kenan"),
    ("Sinem", "Çinar"),
    ("Esra", "Gönenen"),
)


def ask_email(full_name):
    """Yeni İK kullanıcısı için benzersiz e-posta adresi alır."""
    while True:
        email = input(f"{full_name} - e-posta: ").strip().lower()

        if (
            not email
            or email.count("@") != 1
            or " " in email
            or not email.split("@", 1)[0]
            or "." not in email.split("@", 1)[1]
        ):
            print("Geçerli bir e-posta adresi girin.")
            continue

        if User.query.filter_by(email=email).first() is not None:
            print("Bu e-posta zaten kayıtlı. Başka bir adres girin.")
            continue

        return email


def ask_password(full_name):
    """Şifreyi ekranda göstermeden alır ve doğrular."""
    while True:
        password = getpass(f"{full_name} - şifre: ")
        if (
            len(password) < 8
            or not any(char.isalpha() for char in password)
            or not any(char.isdigit() for char in password)
        ):
            print("Şifre en az 8 karakter, bir harf ve bir rakam içermeli.")
            continue

        confirmation = getpass("Şifre tekrar: ")
        if password != confirmation:
            print("Şifreler eşleşmedi. Tekrar deneyin.")
            continue

        return generate_password_hash(password)


def initialize_database():
    """Eksik tabloları ve mevcut olmayan üç İK hesabını oluşturur."""
    app = create_app()

    with app.app_context():
        db.create_all()
        print("ATS veritabanı tabloları kontrol edildi.")

        authorized_names = set(HR_EMPLOYEES)
        existing_hr = User.query.filter_by(role="hr").all()
        unexpected_hr = [
            user
            for user in existing_hr
            if (user.first_name, user.last_name) not in authorized_names
        ]
        if unexpected_hr:
            raise RuntimeError(
                "Veritabanında tanımlı üç kişi dışında İK hesabı bulundu. "
                "Verileri değiştirmeden önce hesapları inceleyin."
            )

        added = 0
        try:
            for first_name, last_name in HR_EMPLOYEES:
                full_name = f"{first_name} {last_name}"
                existing = User.query.filter_by(
                    first_name=first_name,
                    last_name=last_name,
                    role="hr",
                ).first()

                if existing is not None:
                    print(f"{full_name}: İK hesabı zaten var, atlandı.")
                    continue

                print(f"\n{full_name} için İK hesabı oluşturuluyor.")
                email = ask_email(full_name)
                password_hash = ask_password(full_name)

                db.session.add(
                    User(
                        first_name=first_name,
                        last_name=last_name,
                        email=email,
                        password_hash=password_hash,
                        role="hr",
                    )
                )
                added += 1

            db.session.commit()
        except BaseException:
            db.session.rollback()
            raise

        print(f"\nİşlem tamamlandı. Yeni oluşturulan İK hesabı: {added}")


if __name__ == "__main__":
    initialize_database()