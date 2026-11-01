"""ESE İş Başvuru ve Aday Takip Sistemi."""

import sqlite3

from flask import Flask
from sqlalchemy import event
from sqlalchemy.engine import Engine

from extensions import db

# ============================================================
# SQLITE FOREIGN KEY KONTROLÜ
# ============================================================


@event.listens_for(Engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    """SQLite bağlantılarında yabancı anahtar denetimini açar."""

    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


# ============================================================
# FLASK UYGULAMA FABRİKASI
# ============================================================


def create_app():
    """Flask uygulamasını oluşturur ve yapılandırır."""

    app = Flask(__name__)

    # Veritabanı yapılandırması
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///ats.db"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    # SQLAlchemy bağlantısını başlat
    db.init_app(app)

    # Ana sayfa
    @app.route("/")
    def index():
        """Ana sayfayı görüntüler."""
        return "ESE ATS - Uygulama başarıyla çalışıyor!"

    return app


# ============================================================
# UYGULAMAYI BAŞLAT
# ============================================================


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
