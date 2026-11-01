"""ESE İş Başvuru ve Aday Takip Sistemi."""

from flask import Flask


def create_app():
    """Flask uygulamasını oluşturur."""
    app = Flask(__name__)

    @app.route("/")
    def index():
        """Ana sayfayı görüntüler."""
        return "ESE ATS - Uygulama başarıyla çalışıyor!"

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
