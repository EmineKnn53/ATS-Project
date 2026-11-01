"""ATS veritabanı tablolarını oluşturma işlemleri."""

import models  # noqa: F401
from app import app
from extensions import db


def initialize_database():
    """Eksik veritabanı tablolarını oluşturur."""

    with app.app_context():
        db.create_all()

        print("ATS veritabani tablolari basariyla olusturuldu.")


if __name__ == "__main__":
    initialize_database()
