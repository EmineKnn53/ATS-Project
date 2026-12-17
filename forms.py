"""ESE ATS form tanımları ve veri doğrulama kuralları."""

from flask_wtf import FlaskForm
from wtforms import (
    HiddenField,
    PasswordField,
    StringField,
    SubmitField,
    ValidationError,
)
from wtforms.validators import (
    AnyOf,
    DataRequired,
    Email,
    EqualTo,
    Length,
    Regexp,
)


class RegistrationForm(FlaskForm):
    """Aday kayıt formu."""

    first_name = StringField(
        "Ad",
        validators=[
            DataRequired(
                message="Ad alanı zorunludur."
            ),
            Length(
                min=2,
                max=100,
                message="Ad 2 ile 100 karakter arasında olmalıdır.",
            ),
        ],
    )

    last_name = StringField(
        "Soyad",
        validators=[
            DataRequired(
                message="Soyad alanı zorunludur."
            ),
            Length(
                min=2,
                max=100,
                message="Soyad 2 ile 100 karakter arasında olmalıdır.",
            ),
        ],
    )

    email = StringField(
        "E-posta",
        validators=[
            DataRequired(
                message="E-posta adresi zorunludur."
            ),
            Length(
                max=254,
                message="E-posta en fazla 254 karakter olabilir.",
            ),
            Email(
                message="Geçerli bir e-posta adresi giriniz."
            ),
        ],
    )

    password = PasswordField(
        "Şifre",
        validators=[
            DataRequired(
                message="Şifre zorunludur."
            ),
            Length(
                min=8,
                message="Şifre en az 8 karakter olmalıdır.",
            ),
            Regexp(
                r"^(?=.*[A-Za-z])(?=.*[0-9]).+$",
                message=(
                    "Şifre en az bir harf ve bir rakam içermelidir."
                ),
            ),
        ],
    )

    confirm_password = PasswordField(
        "Şifre Tekrar",
        validators=[
            DataRequired(
                message="Şifre tekrarı zorunludur."
            ),
            EqualTo(
                "password",
                message="Şifreler birbiriyle eşleşmiyor.",
            ),
        ],
    )

    submit = SubmitField("Kayıt Ol")

    def validate_email(self, field):
        """E-postanın küçük harfle ve boşluksuz yazılmasını kontrol eder."""
        email = field.data

        if not isinstance(email, str):
            raise ValidationError(
                "Geçerli bir e-posta adresi giriniz."
            )

        if email != email.strip():
            raise ValidationError(
                "E-posta adresinin başında veya sonunda boşluk olamaz."
            )

        if email != email.lower():
            raise ValidationError(
                "E-posta adresini küçük harflerle yazınız."
            )


class LoginForm(FlaskForm):
    """Aday ve İK yetkilisi giriş formu."""

    role = HiddenField(
        "Kullanıcı Türü",
        default="candidate",
        validators=[
            DataRequired(
                message="Kullanıcı türü zorunludur."
            ),
            AnyOf(
                values=["candidate", "hr"],
                message="Geçersiz kullanıcı türü.",
            ),
        ],
    )

    email = StringField(
        "E-posta",
        validators=[
            DataRequired(
                message="E-posta adresi zorunludur."
            ),
            Length(
                max=254,
                message="E-posta en fazla 254 karakter olabilir.",
            ),
            Email(
                message="Geçerli bir e-posta adresi giriniz."
            ),
        ],
    )

    password = PasswordField(
        "Şifre",
        validators=[
            DataRequired(
                message="Şifre zorunludur."
            ),
        ],
    )

    submit = SubmitField("Giriş Yap")


class PasswordResetForm(FlaskForm):
    """Adayın kurtarma koduyla yeni şifre belirlemesini sağlar."""

    email = StringField(
        "E-posta",
        validators=[
            DataRequired(message="E-posta adresi zorunludur."),
            Length(
                max=254,
                message="E-posta en fazla 254 karakter olabilir.",
            ),
            Email(message="Geçerli bir e-posta adresi giriniz."),
        ],
    )

    recovery_code = StringField(
        "Kurtarma Kodu",
        validators=[
            DataRequired(message="Kurtarma kodu zorunludur."),
            Length(
                max=128,
                message="Geçerli bir kurtarma kodu giriniz.",
            ),
        ],
    )

    new_password = PasswordField(
        "Yeni Şifre",
        validators=[
            DataRequired(message="Yeni şifre zorunludur."),
            Length(
                min=8,
                message="Şifre en az 8 karakter olmalıdır.",
            ),
            Regexp(
                r"^(?=.*[A-Za-z])(?=.*[0-9]).+$",
                message="Şifre en az bir harf ve bir rakam içermelidir.",
            ),
        ],
    )

    confirm_password = PasswordField(
        "Yeni Şifre Tekrarı",
        validators=[
            DataRequired(message="Şifre tekrarı zorunludur."),
            EqualTo(
                "new_password",
                message="Şifreler birbiriyle eşleşmiyor.",
            ),
        ],
    )

    submit = SubmitField("Şifreyi Sıfırla")
