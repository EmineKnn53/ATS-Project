"""ESE İş Başvuru ve Aday Takip Sistemi."""

from flask import Flask

from extensions import db


def create_app():
    """Flask uygulamasını oluşturur ve yapılandırır."""
    app = Flask(__name__)

    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///ats.db"
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    db.init_app(app)

    @app.route("/")
    def index():
        """Ana sayfayı görüntüler."""
        return "ESE ATS - Uygulama başarıyla çalışıyor!"

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
