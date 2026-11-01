"""ESE İş Başvuru ve Aday Takip Sistemi."""

import os
import secrets
import sqlite3

from flask import Flask, make_response, render_template
from sqlalchemy import event
from sqlalchemy.engine import Engine

from auth_service import RegistrationError, register_candidate
from extensions import db
from forms import RegistrationForm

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


def create_app(test_config=None):
    """Flask uygulamasını oluşturur ve yapılandırır.

    Args:
        test_config: Testler için kullanılacak isteğe bağlı ayarlar.

    Returns:
        Flask: Yapılandırılmış Flask uygulaması.
    """

    app = Flask(__name__)

    # ========================================================
    # GÜVENLİK YAPILANDIRMASI
    # ========================================================

    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

    # ========================================================
    # VERİTABANI YAPILANDIRMASI
    # ========================================================

    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///ats.db"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    # ========================================================
    # TEST YAPILANDIRMASI
    # ========================================================

    # Testler gerektiğinde farklı veritabanı kullanabilir.
    if test_config is not None:
        app.config.update(test_config)

    # SQLAlchemy bağlantısını başlat.
    db.init_app(app)

    # ========================================================
    # ANA SAYFA
    # ========================================================

    @app.route("/")
    def index():
        """Ana sayfayı görüntüler."""

        return "ESE ATS - Uygulama başarıyla çalışıyor!"

    # ========================================================
    # ADAY KAYIT SAYFASI
    # ========================================================

    @app.route("/register", methods=["GET", "POST"])
    def register():
        """Aday kayıt formunu gösterir ve yeni aday kaydeder."""

        form = RegistrationForm()

        # Form gönderildiğinde doğrulama yap.
        if form.validate_on_submit():

            try:
                # Yeni aday hesabını oluştur.
                user, recovery_code = register_candidate(
                    first_name=form.first_name.data,
                    last_name=form.last_name.data,
                    email=form.email.data,
                    password=form.password.data,
                )

            except RegistrationError as error:
                # Kayıt sırasında oluşan hatayı göster.
                form.email.errors.append(str(error))

            else:
                # Kurtarma kodu yalnızca kayıt sonrasında gösterilir.
                message = (
                    "Kaydınız başarıyla oluşturuldu.\n\n"
                    f"Kullanıcı: {user.first_name} {user.last_name}\n"
                    f"Kurtarma kodunuz: {recovery_code}\n\n"
                    "Bu kodu güvenli bir yerde saklayın. "
                    "Kod daha sonra tekrar gösterilmeyecektir."
                )

                response = make_response(message, 201)

                response.headers["Content-Type"] = "text/plain; charset=utf-8"

                response.headers["Cache-Control"] = "no-store"

                return response

        # GET isteğinde veya doğrulama başarısızsa formu göster.
        return render_template(
            "register.html",
            form=form,
        )

    return app


# ============================================================
# UYGULAMAYI BAŞLAT
# ============================================================


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
