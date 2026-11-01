"""ESE ATS uygulamasında kullanılan formlar."""

from flask_wtf import FlaskForm
from wtforms import PasswordField, StringField, SubmitField
from wtforms.validators import (
    DataRequired,
    EqualTo,
    Length,
    Regexp,
    ValidationError,
)


class RegistrationForm(FlaskForm):
    """Aday kayıt bilgilerinin doğrulama formu."""

    first_name = StringField(
        "Ad",
        validators=[
            DataRequired(message="Ad alanı zorunludur."),
            Length(
                max=100,
                message="Ad en fazla 100 karakter olabilir.",
            ),
        ],
    )

    last_name = StringField(
        "Soyad",
        validators=[
            DataRequired(message="Soyad alanı zorunludur."),
            Length(
                max=100,
                message="Soyad en fazla 100 karakter olabilir.",
            ),
        ],
    )

    email = StringField(
        "E-posta",
        validators=[
            DataRequired(message="E-posta alanı zorunludur."),
            Length(
                max=254,
                message="E-posta en fazla 254 karakter olabilir.",
            ),
            Regexp(
                r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
                message="Geçerli bir e-posta adresi giriniz.",
            ),
        ],
    )

    password = PasswordField(
        "Şifre",
        validators=[
            DataRequired(message="Şifre alanı zorunludur."),
            Length(
                min=8,
                message="Şifre en az 8 karakter olmalıdır.",
            ),
            Regexp(
                r"^(?=.*[A-Za-z])(?=.*\d).+$",
                message="Şifre en az bir harf ve bir rakam içermelidir.",
            ),
        ],
    )

    confirm_password = PasswordField(
        "Şifre Tekrarı",
        validators=[
            DataRequired(message="Şifre tekrarı zorunludur."),
            EqualTo(
                "password",
                message="Şifreler birbiriyle eşleşmiyor.",
            ),
        ],
    )

    submit = SubmitField("Kayıt Ol")

    def validate_email(self, field):
        """E-posta adresinin küçük harfli ve boşluksuz olmasını sağlar."""

        normalized_email = field.data.strip().lower()

        if field.data != normalized_email:
            raise ValidationError(
                "E-posta adresini küçük harflerle ve boşluksuz giriniz."
            )
