"""ESE İş Başvuru ve Aday Takip Sistemi."""

import os
import secrets
import sqlite3

from flask import (
    Flask,
    make_response,
    redirect,
    render_template,
    session,
    url_for,
)
from sqlalchemy import event
from sqlalchemy.engine import Engine

from auth_service import RegistrationError, register_candidate
from extensions import db
from forms import LoginForm, RegistrationForm
from login_service import LoginError, authenticate_candidate


@event.listens_for(Engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    """SQLite bağlantılarında yabancı anahtar denetimini açar."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(test_config=None):
    """Flask uygulamasını oluşturur ve yapılandırır."""
    app = Flask(__name__)

    # Uygulamanın güvenlik anahtarı.
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

    # SQLite veritabanı yapılandırması.
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///ats.db"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    # Oturum tarayıcı kapatıldığında sona ersin.
    app.config["SESSION_PERMANENT"] = False

    # Testler için özel yapılandırma desteği.
    if test_config is not None:
        app.config.update(test_config)

    db.init_app(app)

    # =========================================================
    # ANA SAYFA
    # =========================================================

    @app.route("/")
    def index():
        """Ana sayfayı görüntüler."""
        return "ESE ATS - Uygulama başarıyla çalışıyor!"

    # =========================================================
    # ADAY KAYIT
    # =========================================================

    @app.route("/register", methods=["GET", "POST"])
    def register():
        """Yeni aday hesabı oluşturur."""
        form = RegistrationForm()

        if form.validate_on_submit():
            try:
                user, recovery_code = register_candidate(
                    first_name=form.first_name.data,
                    last_name=form.last_name.data,
                    email=form.email.data,
                    password=form.password.data,
                )

            except RegistrationError as error:
                form.email.errors.append(str(error))

            else:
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

        return render_template(
            "register.html",
            form=form,
        )

    # =========================================================
    # ADAY GİRİŞ
    # =========================================================

    @app.route("/login", methods=["GET", "POST"])
    def login():
        """Adayın giriş bilgilerini doğrular ve oturum oluşturur."""
        form = LoginForm()
        login_error = None

        if form.validate_on_submit():
            try:
                user = authenticate_candidate(
                    email=form.email.data,
                    password=form.password.data,
                )

            except LoginError as error:
                login_error = str(error)

            else:
                # Önceki oturum bilgilerini temizle.
                session.clear()

                # Giriş yapan adayın bilgilerini sakla.
                session["user_id"] = user.id
                session["role"] = user.role

                # Kalıcı oturum kullanılmaz.
                session.permanent = False

                # Aday paneli tamamlanana kadar ana sayfaya yönlendir.
                return redirect(url_for("index"))

        return render_template(
            "login.html",
            form=form,
            login_error=login_error,
        )

    # =========================================================
    # ADAY ÇIKIŞ
    # =========================================================

    @app.route("/logout", methods=["POST"])
    def logout():
        """Kullanıcının oturumunu güvenli şekilde sonlandırır."""
        session.clear()

        return redirect(url_for("login"))

    return app


# Flask uygulaması.
app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
