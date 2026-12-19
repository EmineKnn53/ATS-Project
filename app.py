"""ESE İş Başvuru ve Aday Takip Sistemi."""

import json
from io import BytesIO
from datetime import datetime, timedelta, timezone
import os
import secrets
from functools import wraps
import sqlite3
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    g,
    make_response,
    request,
    redirect,
    render_template,
    session,
    send_file,
    url_for,
)
from sqlalchemy import event
from sqlalchemy.engine import Engine
from flask_wtf import FlaskForm
from flask_wtf.csrf import generate_csrf, validate_csrf
from wtforms.validators import ValidationError

from services.application_service import (
    ApplicationServiceError,
    create_application,
    has_application,
    list_candidate_applications,
    get_candidate_application,
    get_candidate_application_history,
    validate_application_eligibility,
    withdraw_application,
    update_candidate_application,
    APPLICATION_STATUSES,
    HR_STATUS_TRANSITIONS,
    list_hr_applications,
    get_hr_application,
    get_hr_application_history,
    update_hr_application_status,
)
from services.cv_service import CVServiceError, delete_cv, download_cv, upload_cv
from services.auth_service import RegistrationError, register_candidate
from services.profile_service import (
    ProfileError,
    get_candidate_profile,
    update_candidate_profile,
    change_candidate_password,
)
from extensions import db
from forms import (
    JobPostingForm, LoginForm, PasswordResetForm, RegistrationForm,
    ProfileUpdateForm, PasswordChangeForm,
)
from models import Application, Interview, JobPosting, User
from services.interview_service import (
    InterviewServiceError,
    list_hr_interviews,
    get_hr_interview,
    schedule_interview,
    reschedule_interview,
    complete_interview,
)
from services.job_service import (
    JOB_STATUSES,
    JobServiceError,
    close_job,
    create_job,
    delete_draft_job,
    get_hr_job,
    get_public_job,
    list_hr_jobs,
    list_job_edit_history,
    list_job_status_history,
    list_open_jobs,
    publish_job,
    reopen_job,
    update_job,
)
from services.report_service import (
    ReportServiceError,
    STATUS_LABELS,
    get_report,
    export_report_csv,
)

from services.login_service import LoginError, authenticate_candidate, authenticate_hr
from services.password_reset_service import (
    PasswordResetError,
    reset_candidate_password,
)


@event.listens_for(Engine, "connect")
def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
    """SQLite bağlantılarında yabancı anahtar denetimini açar."""
    if isinstance(dbapi_connection, sqlite3.Connection):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


def create_app(test_config=None):
    """Flask uygulamasını oluşturur ve yapılandırır."""
    load_dotenv()
    app = Flask(__name__)

    # Uygulamanın güvenlik anahtarı.
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY") or secrets.token_hex(32)

    # Ortak PostgreSQL bağlantısı; test yapılandırması önceliklidir.
    app.config["SQLALCHEMY_DATABASE_URI"] = (
        os.environ.get("DATABASE_URL") or "sqlite:///ats.db"
    )
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

    # Oturum tarayıcı kapatıldığında sona ersin.
    app.config["SESSION_PERMANENT"] = False
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["SESSION_COOKIE_SECURE"] = (
        os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    )

    # Testler için özel yapılandırma desteği.
    if test_config is not None:
        if "SQLALCHEMY_DATABASE_URI" not in test_config:
            app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///:memory:"
        app.config.update(test_config)

    db.init_app(app)
    app.jinja_env.globals["csrf_token"] = generate_csrf

    @app.template_filter("istanbul_datetime")
    def istanbul_datetime(value, date_format="%d.%m.%Y %H:%M"):
        """UTC tarihlerini Türkiye saatiyle görüntüler."""
        if value is None:
            return "—"
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        try:
            local_zone = ZoneInfo("Europe/Istanbul")
        except ZoneInfoNotFoundError:
            # Windows sistemlerinde IANA verisi yoksa güncel Türkiye saati.
            local_zone = timezone(timedelta(hours=3))
        return value.astimezone(local_zone).strftime(date_format)

    # =========================================================
    # ANA SAYFA
    # =========================================================

    @app.route("/")
    def index():
        """Kullanıcıları rollerine göre yönetim paneline veya ilan ekranına yönlendirir."""
        if session.get("role") == "hr":
            return redirect(url_for("hr_dashboard"))
        if session.get("role") == "candidate":
            return redirect(url_for("candidate_jobs"))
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
                # Kod kayıt sırasında yalnızca bu yanıt içinde gösterilir.
                # Oturuma, URL'ye veya loglara kaydedilmez.
                response = make_response(
                    render_template(
                        "registration_success.html",
                        recovery_code=recovery_code,
                    ),
                    201,
                )
                response.headers["Cache-Control"] = "private, no-store"
                response.headers["Pragma"] = "no-cache"
                response.headers["Referrer-Policy"] = "no-referrer"
                return response

        return render_template(
            "register.html",
            form=form,
        )

    # =========================================================
    # ADAY VE İK GİRİŞ
    # =========================================================

    @app.route("/login", methods=["GET", "POST"])
    def login():
        """Seçilen kullanıcı rolüne göre giriş bilgilerini doğrular."""
        form = LoginForm()
        login_error = None

        if form.validate_on_submit():
            try:
                if form.role.data == "hr":
                    user = authenticate_hr(
                        email=form.email.data,
                        password=form.password.data,
                    )
                else:
                    user = authenticate_candidate(
                        email=form.email.data,
                        password=form.password.data,
                    )

            except LoginError as error:
                login_error = str(error)

            else:
                # Önceki oturum bilgilerini temizle.
                session.clear()

                # Giriş yapan kullanıcının bilgilerini sakla.
                session["user_id"] = user.id
                session["role"] = user.role

                # Kalıcı oturum kullanılmaz.
                session.permanent = False

                # Mevcut login rota testleriyle uyumlu ana sayfaya yönlendir.
                # Ana sayfa kullanıcıları rollerine göre ilgili ekrana aktarır.
                return redirect(url_for("index"))

        return render_template(
            "login.html",
            form=form,
            login_error=login_error,
        )

    # =========================================================
    # ADAY ŞİFRE KURTARMA
    # =========================================================

    @app.route("/forgot-password", methods=["GET", "POST"])
    def forgot_password():
        """Kurtarma koduyla aday şifresini güvenli şekilde sıfırlar."""
        form = PasswordResetForm()
        reset_error = None

        if form.validate_on_submit():
            try:
                _, new_recovery_code = reset_candidate_password(
                    email=form.email.data,
                    recovery_code=form.recovery_code.data,
                    new_password=form.new_password.data,
                )
            except PasswordResetError as error:
                reset_error = str(error)
            else:
                # Şifresi değişen kullanıcının bu tarayıcıdaki oturumunu kapat.
                session.clear()
                # Yeni kod yalnızca bu yanıt içinde gösterilir.
                response = make_response(
                    render_template(
                        "registration_success.html",
                        recovery_code=new_recovery_code,
                        password_reset=True,
                    ),
                    200,
                )
                response.headers["Cache-Control"] = "private, no-store"
                response.headers["Pragma"] = "no-cache"
                response.headers["Referrer-Policy"] = "no-referrer"
                return response

        response = make_response(
            render_template(
                "forgot_password.html",
                form=form,
                reset_error=reset_error,
            )
        )
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    # =========================================================
    # ADAY VE İK ÇIKIŞ
    # =========================================================

    @app.route("/logout", methods=["POST"])
    def logout():
        """Kullanıcının oturumunu güvenli şekilde sonlandırır."""
        require_action_csrf()
        session.clear()

        return redirect(url_for("login"))

    # =========================================================
    # KULLANICI ROLÜ VE YETKİLENDİRME
    # =========================================================

    def require_role(required_role):
        """Giriş ve rol kontrolünü hem oturum hem veritabanıyla doğrular."""
        def decorate(view):
            @wraps(view)
            def wrapped(*args, **kwargs):
                user_id = session.get("user_id")
                role = session.get("role")

                if type(user_id) is not int or role not in ("candidate", "hr"):
                    session.clear()
                    return redirect(url_for("login"))

                user = db.session.get(User, user_id)
                if user is None or user.role != role:
                    session.clear()
                    return redirect(url_for("login"))

                if user.role != required_role:
                    abort(403)

                g.current_user = user
                response = make_response(view(*args, **kwargs))
                response.headers["Cache-Control"] = "private, no-store"
                return response
            return wrapped
        return decorate

    def require_action_csrf():
        """Flask-WTF kullanılmayan durum değiştirme POST'larını korur."""
        if app.config.get("WTF_CSRF_ENABLED", True):
            try:
                validate_csrf(request.form.get("csrf_token", ""))
            except ValidationError:
                abort(400, description="Geçersiz veya eksik güvenlik doğrulaması.")

    # =========================================================
    # ADAY: PROFİL YÖNETİMİ
    # =========================================================

    def _render_candidate_profile(profile_form=None, password_form=None):
        """Profil ekranındaki iki bağımsız formu hazırlar."""
        user = get_candidate_profile(g.current_user.id)
        if profile_form is None:
            profile_form = ProfileUpdateForm(formdata=None, obj=user)
        if password_form is None:
            password_form = PasswordChangeForm(formdata=None)
        return render_template(
            "candidate/profile.html",
            profile_form=profile_form,
            password_form=password_form,
            email=user.email,
            candidate_name=f"{user.first_name} {user.last_name}",
        )

    @app.route("/profile", methods=["GET"])
    @require_role("candidate")
    def candidate_profile():
        """Adayın kendi profilini gösterir."""
        return _render_candidate_profile()

    @app.route("/profile/update", methods=["POST"])
    @require_role("candidate")
    def candidate_profile_update():
        """Adayın yalnızca ad ve soyadını günceller."""
        require_action_csrf()
        form = ProfileUpdateForm()
        if form.validate_on_submit():
            try:
                update_candidate_profile(
                    g.current_user.id, form.first_name.data, form.last_name.data,
                )
            except ProfileError as error:
                flash(str(error), "error")
            else:
                flash("Profil bilgileriniz güncellendi.", "success")
                return redirect(url_for("candidate_profile"), code=303)
        return _render_candidate_profile(profile_form=form)

    @app.route("/profile/password", methods=["POST"])
    @require_role("candidate")
    def candidate_password_change():
        """Adayın mevcut şifresini doğrulayarak yeni şifresini kaydeder."""
        require_action_csrf()
        form = PasswordChangeForm()
        if form.validate_on_submit():
            try:
                change_candidate_password(
                    g.current_user.id, form.current_password.data,
                    form.new_password.data,
                )
            except ProfileError as error:
                flash(str(error), "error")
            else:
                flash("Şifreniz başarıyla güncellendi.", "success")
                return redirect(url_for("candidate_profile"), code=303)
        # Şifre değerlerini yanıt şablonuna taşımayız.
        for field in (form.current_password, form.new_password, form.confirm_password):
            field.data = None
            field.raw_data = None
        return _render_candidate_profile(password_form=form)

    # =========================================================
    # ADAY: AÇIK İLANLAR
    # =========================================================

    @app.route("/jobs", methods=["GET"])
    @require_role("candidate")
    def candidate_jobs():
        """Adaya sadece açık ilanları ve pozisyon aramasını sunar."""
        search = request.args.get("search", "")
        jobs = list_open_jobs(search=search)
        return render_template(
            "candidate/jobs.html", jobs=jobs, search=search,
            candidate_name=f"{g.current_user.first_name} {g.current_user.last_name}",
        )

    @app.route("/jobs/<int:job_id>", methods=["GET"])
    @require_role("candidate")
    def candidate_job_detail(job_id):
        """Açık ilanı aday için detaylı olarak gösterir."""
        try:
            job = get_public_job(job_id)
        except JobServiceError:
            abort(404)
        return render_template(
            "candidate/job_detail.html", job=job,
            candidate_name=f"{g.current_user.first_name} {g.current_user.last_name}",
            already_applied=has_application(g.current_user.id, job_id),
        )

    # =========================================================
    # ADAY: İŞ BAŞVURUSU
    # =========================================================

    @app.route("/jobs/<int:job_id>/apply", methods=["GET", "POST"])
    @require_role("candidate")
    def candidate_apply(job_id):
        """Adayın açık ilana PDF CV ile başvurmasını sağlar."""
        candidate_id = g.current_user.id
        candidate_name = f"{g.current_user.first_name} {g.current_user.last_name}"
        if request.method == "POST":
            require_action_csrf()

        try:
            job = get_public_job(job_id)
        except JobServiceError:
            abort(404)

        try:
            validate_application_eligibility(candidate_id, job_id)
        except ApplicationServiceError as error:
            flash(str(error), "error")
            return redirect(url_for("candidate_job_detail", job_id=job_id))

        error_message = None
        cover_letter = ""
        if request.method == "POST":
            cover_letter = request.form.get("cover_letter", "")
            cv_path = None
            try:
                cv_path, cv_name = upload_cv(candidate_id, request.files.get("cv"))
                create_application(
                    candidate_id, job_id,
                    cv_path=cv_path,
                    cv_original_name=cv_name,
                    cover_letter=cover_letter,
                )
            except (ApplicationServiceError, CVServiceError) as error:
                error_message = str(error)
            except Exception:
                app.logger.error("Başvuru işlemi sırasında beklenmeyen hata.")
                error_message = "Başvuru kaydedilemedi. Lütfen tekrar deneyin."
            else:
                flash("Başvurunuz başarıyla alındı.", "success")
                return redirect(url_for("candidate_job_detail", job_id=job_id))

            if cv_path is not None:
                try:
                    delete_cv(cv_path)
                except CVServiceError:
                    app.logger.error("Başarısız başvurunun CV dosyası temizlenemedi.")

        return render_template(
            "candidate/apply.html",
            job=job,
            candidate_name=candidate_name,
            action_form=FlaskForm(),
            error_message=error_message,
            cover_letter=cover_letter,
        )

    # =========================================================
    # ADAY: BAŞVURULARIM VE BAŞVURU DETAYI
    # =========================================================

    @app.route("/applications", methods=["GET"])
    @require_role("candidate")
    def candidate_applications():
        """Adayın kendi başvurularını listeler."""
        applications = list_candidate_applications(g.current_user.id)
        job_ids = {application.job_posting_id for application in applications}
        job_titles = {}
        if job_ids:
            jobs = JobPosting.query.filter(JobPosting.id.in_(job_ids)).all()
            job_titles = {job.id: job.title for job in jobs}
        response = make_response(render_template(
            "candidate/applications.html",
            applications=applications,
            job_titles=job_titles,
            candidate_name=f"{g.current_user.first_name} {g.current_user.last_name}",
        ))
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/applications/<int:application_id>", methods=["GET"])
    @require_role("candidate")
    def candidate_application_detail(application_id):
        """Adayın kendi başvurusunu ve durum geçmişini gösterir."""
        try:
            application = get_candidate_application(g.current_user.id, application_id)
            history = get_candidate_application_history(g.current_user.id, application_id)
        except ApplicationServiceError:
            abort(404)
        job = db.session.get(JobPosting, application.job_posting_id)
        if job is None:
            abort(404)
        interview = Interview.query.filter_by(application_id=application.id).one_or_none()
        response = make_response(render_template(
            "candidate/application_detail.html",
            application=application,
            job=job,
            interview=interview,
            history=history,
            candidate_name=f"{g.current_user.first_name} {g.current_user.last_name}",
            action_form=FlaskForm(),
        ))
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/applications/<int:application_id>/cv", methods=["GET"])
    @require_role("candidate")
    def candidate_application_cv(application_id):
        """Adayın kendi CV dosyasını özel depolamadan görüntüler."""
        try:
            application = get_candidate_application(g.current_user.id, application_id)
        except ApplicationServiceError:
            abort(404)

        try:
            content = download_cv(application.cv_path)
        except CVServiceError:
            app.logger.warning("CV dosyası alınamadı.")
            abort(502, description="CV dosyası şu anda görüntülenemiyor.")

        response = send_file(
            BytesIO(content),
            mimetype="application/pdf",
            as_attachment=False,
            download_name=application.cv_original_name,
            conditional=False,
            etag=False,
            max_age=0,
        )
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.route("/applications/<int:application_id>/edit", methods=["GET", "POST"])
    @require_role("candidate")
    def candidate_application_edit(application_id):
        """Adayin kendi basvurusunun CV ve on yazisini gunceller."""
        candidate_id = g.current_user.id
        if request.method == "POST":
            require_action_csrf()
        try:
            application = get_candidate_application(candidate_id, application_id)
        except ApplicationServiceError:
            abort(404)
        if application.status != "received":
            abort(403, description="Bu durumdaki başvuru güncellenemez.")
        job = db.session.get(JobPosting, application.job_posting_id)
        if job is None:
            abort(404)

        cover_letter = application.cover_letter or ""
        error_message = None
        if request.method == "POST":
            cover_letter = request.form.get("cover_letter", cover_letter)
            new_path = None
            new_name = None
            cv_file = request.files.get("cv")
            try:
                if cv_file is not None and cv_file.filename:
                    new_path, new_name = upload_cv(candidate_id, cv_file)
                _, old_path = update_candidate_application(
                    candidate_id, application_id,
                    cover_letter=cover_letter,
                    cv_path=new_path,
                    cv_original_name=new_name,
                )
            except (ApplicationServiceError, CVServiceError) as error:
                error_message = str(error)
                if new_path is not None:
                    try:
                        delete_cv(new_path)
                    except CVServiceError:
                        app.logger.warning("Başarısız güncellemenin CV dosyası temizlenemedi.")
            except Exception:
                db.session.rollback()
                app.logger.error("Başvuru güncellemesinde beklenmeyen hata.")
                # Commit sonucu belirsizse yeni dosyayi silmek veri kaybina yol acabilir.
                # Dosyayi koru; daha sonra referans kontroluyle temizlenebilir.
                if new_path is not None:
                    app.logger.warning("Yeni CV için depolama bütünlüğü kontrolü gerekli.")
                error_message = "Başvuru güncellenemedi. Lütfen tekrar deneyin."
            else:
                if old_path is not None:
                    try:
                        delete_cv(old_path)
                    except CVServiceError:
                        app.logger.warning("Eski CV dosyası temizlenemedi.")
                flash("Başvurunuz başarıyla güncellendi.", "success")
                return redirect(url_for(
                    "candidate_application_detail", application_id=application_id
                ), code=303)

        response = make_response(render_template(
            "candidate/application_edit.html",
            application=application,
            job=job,
            candidate_name=f"{g.current_user.first_name} {g.current_user.last_name}",
            action_form=FlaskForm(),
            cover_letter=cover_letter,
            error_message=error_message,
        ))
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/applications/<int:application_id>/withdraw", methods=["POST"])
    @require_role("candidate")
    def candidate_application_withdraw(application_id):
        """Adayın kendi başvurusunu güvenli şekilde geri çeker."""
        require_action_csrf()
        candidate_id = g.current_user.id
        try:
            get_candidate_application(candidate_id, application_id)
        except ApplicationServiceError:
            abort(404)

        try:
            withdraw_application(candidate_id, application_id)
        except ApplicationServiceError as error:
            flash(str(error), "error")
        else:
            flash("Başvurunuz başarıyla geri çekildi.", "success")

        return redirect(url_for(
            "candidate_application_detail", application_id=application_id
        ), code=303)

    # =========================================================
    # İK: İLAN LİSTESİ, OLUŞTURMA, DETAY VE DÜZENLEME
    # =========================================================

    @app.route("/hr/dashboard", methods=["GET"])
    @require_role("hr")
    def hr_dashboard():
        """İK ekibinin günlük çalışma merkezini gösterir."""
        now = datetime.now(timezone.utc)
        utc_now = now.replace(tzinfo=None)
        hr_team = User.query.filter_by(role="hr").order_by(
            User.first_name, User.last_name, User.id
        ).all()
        pending = {
            "received": Application.query.filter_by(status="received").count(),
            "under_review": Application.query.filter_by(status="under_review").count(),
        }
        upcoming_query = Interview.query.filter(
            Interview.status == "scheduled", Interview.scheduled_at >= utc_now
        )
        pending["upcoming"] = upcoming_query.count()
        upcoming_interviews = []
        for interview in upcoming_query.order_by(
            Interview.scheduled_at, Interview.id
        ).limit(5).all():
            application = db.session.get(Application, interview.application_id)
            if application is None:
                continue
            candidate = db.session.get(User, application.candidate_id)
            job = db.session.get(JobPosting, application.job_posting_id)
            upcoming_interviews.append({
                "id": interview.id, "scheduled_at": interview.scheduled_at,
                "candidate_name": f"{candidate.first_name} {candidate.last_name}"
                if candidate else "Bilinmiyor",
                "job_title": job.title if job else "Bilinmiyor",
            })

        response = make_response(render_template(
            "hr/dashboard.html", pending=pending, hr_team=hr_team,
            current_hr_id=g.current_user.id, current_date=now,
            upcoming_interviews=upcoming_interviews,
            hr_name=f"{g.current_user.first_name} {g.current_user.last_name}",
        ))
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/hr/jobs", methods=["GET"])
    @require_role("hr")
    def hr_jobs():
        """İK yetkilisine ilan listesini ve durum filtrelerini gösterir."""
        status = request.args.get("status") or None
        if status is not None and status not in JOB_STATUSES:
            abort(400, description="Geçersiz ilan durumu filtresi.")
        jobs = list_hr_jobs(session["user_id"], status=status)
        return render_template("hr/jobs.html", jobs=jobs, selected_status=status)

    @app.route("/hr/jobs/new", methods=["GET", "POST"])
    @require_role("hr")
    def hr_new_job():
        """İlan formu gönderildiğinde yeni taslak ilan oluşturur."""
        form = JobPostingForm()
        if form.validate_on_submit():
            try:
                job = create_job(
                    session["user_id"],
                    title=form.title.data,
                    department=form.department.data,
                    location=form.location.data,
                    work_type=form.work_type.data,
                    short_description=form.short_description.data,
                    description=form.description.data,
                    requirements=form.requirements.data,
                )
            except JobServiceError as error:
                form.title.errors.append(str(error))
            else:
                flash("İş ilanı taslak olarak oluşturuldu.", "success")
                return redirect(url_for("hr_job_detail", job_id=job.id))

        return render_template(
            "hr/job_form.html", form=form,
            job=None, page_title="Yeni İş İlanı Oluştur",
        )

    @app.route("/hr/jobs/<int:job_id>", methods=["GET"])
    @require_role("hr")
    def hr_job_detail(job_id):
        """İK'ya ilan ayrıntılarını ve ilan durum geçmişini gösterir."""
        try:
            job = get_hr_job(session["user_id"], job_id)
            history = list_job_status_history(session["user_id"], job_id)
            edits = list_job_edit_history(session["user_id"], job_id)
        except JobServiceError:
            abort(404)

        # Tek İK veritabanı: geçmiş kayıtlarındaki user_id -> ad soyad.
        actor_ids = {row.changed_by for row in history}
        actor_ids.update(row.changed_by for row in edits)
        actors = {}
        if actor_ids:
            for user in db.session.query(User).filter(User.id.in_(actor_ids)).all():
                actors[user.id] = f"{user.first_name} {user.last_name}"

        field_names = {
            "title": "Pozisyon adı",
            "department": "Departman",
            "location": "Konum",
            "work_type": "Çalışma türü",
            "short_description": "Kısa açıklama",
            "description": "İş açıklaması",
            "requirements": "Aranan nitelikler",
        }
        activity = []
        for record in history:
            activity.append({
                "kind": "status", "record": record,
                "at": record.changed_at,
                "actor": actors.get(record.changed_by, "Bilinmeyen İK yetkilisi"),
                "fields": [],
            })
        for record in edits:
            changes = json.loads(record.changes_json)
            activity.append({
                "kind": "edit", "record": record,
                "at": record.changed_at,
                "actor": actors.get(record.changed_by, "Bilinmeyen İK yetkilisi"),
                "fields": [field_names.get(key, key) for key in changes],
            })
        # En son işlemi yapan kişi ilk sırada görünür.
        activity.sort(
            key=lambda item: (item["at"] or datetime.min, item["record"].id),
            reverse=True,
        )
        return render_template(
            "hr/job_detail.html",
            job=job,
            history=history,  # Eski detay şablonuyla geriye dönük uyumluluk.
            activity=activity,
            action_form=FlaskForm(),
        )

    @app.route("/hr/jobs/<int:job_id>/edit", methods=["GET", "POST"])
    @require_role("hr")
    def hr_edit_job(job_id):
        """İlan metin alanlarını günceller, ilan durumunu değiştirmez."""
        try:
            job = get_hr_job(session["user_id"], job_id)
        except JobServiceError:
            abort(404)

        form = JobPostingForm(obj=job)
        if form.validate_on_submit():
            try:
                update_job(
                    session["user_id"], job_id,
                    title=form.title.data,
                    department=form.department.data,
                    location=form.location.data,
                    work_type=form.work_type.data,
                    short_description=form.short_description.data,
                    description=form.description.data,
                    requirements=form.requirements.data,
                )
            except JobServiceError as error:
                form.title.errors.append(str(error))
            else:
                flash("İş ilanı güncellendi.", "success")
                return redirect(url_for("hr_job_detail", job_id=job_id))

        return render_template(
            "hr/job_form.html", form=form,
            job=job, page_title="İş İlanını Düzenle",
        )

    # =========================================================
    # İK: İLAN DURUMU DEĞİŞTİRME VE TASLAK SİLME
    # =========================================================

    def _job_action(job_id, operation, success_message):
        """Durum değiştirme işlemini güvenli şekilde çalıştırır."""
        require_action_csrf()
        try:
            operation(session["user_id"], job_id)
        except JobServiceError as error:
            flash(str(error), "error")
        else:
            flash(success_message, "success")
        return redirect(url_for("hr_job_detail", job_id=job_id))

    @app.route("/hr/jobs/<int:job_id>/publish", methods=["POST"])
    @require_role("hr")
    def hr_publish_job(job_id):
        """Taslak ilanı açık duruma geçirir."""
        return _job_action(job_id, publish_job, "İş ilanı yayımlandı.")

    @app.route("/hr/jobs/<int:job_id>/close", methods=["POST"])
    @require_role("hr")
    def hr_close_job(job_id):
        """Açık ilanı kapatır."""
        return _job_action(job_id, close_job, "İş ilanı kapatıldı.")

    @app.route("/hr/jobs/<int:job_id>/reopen", methods=["POST"])
    @require_role("hr")
    def hr_reopen_job(job_id):
        """Kapalı ilanı tekrar başvuruya açar."""
        return _job_action(job_id, reopen_job, "İş ilanı yeniden açıldı.")

    @app.route("/hr/jobs/<int:job_id>/delete", methods=["POST"])
    @require_role("hr")
    def hr_delete_job(job_id):
        """Daha önce yayımlanmamış taslak ilanı siler."""
        require_action_csrf()
        try:
            delete_draft_job(session["user_id"], job_id)
        except JobServiceError as error:
            flash(str(error), "error")
            return redirect(url_for("hr_job_detail", job_id=job_id))
        flash("Taslak ilan silindi.", "success")
        return redirect(url_for("hr_jobs"))

    # =========================================================
    # İK: BAŞVURU LİSTESİ, DETAY VE DURUM YÖNETİMİ
    # =========================================================

    def _hr_application_list(job=None):
        """Genel ve ilana özel başvuru listelerinin ortak görünümü."""
        status = request.args.get("status") or None
        sort = request.args.get("sort", "newest")
        if status is not None and status not in APPLICATION_STATUSES:
            abort(400, description="Geçersiz başvuru durumu filtresi.")
        if sort not in ("newest", "oldest"):
            abort(400, description="Geçersiz sıralama seçeneği.")
        applications = list_hr_applications(
            g.current_user.id, job_id=job.id if job else None,
            status=status, sort=sort,
        )
        candidate_ids = {a.candidate_id for a in applications}
        job_ids = {a.job_posting_id for a in applications}
        candidates = {
            u.id: u for u in User.query.filter(User.id.in_(candidate_ids)).all()
        } if candidate_ids else {}
        jobs = {
            j.id: j for j in JobPosting.query.filter(JobPosting.id.in_(job_ids)).all()
        } if job_ids else {}
        response = make_response(render_template(
            "hr/applications.html", applications=applications,
            candidates=candidates, jobs=jobs, job=job,
            selected_status=status, selected_sort=sort,
            hr_name=f"{g.current_user.first_name} {g.current_user.last_name}",
        ))
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/hr/applications", methods=["GET"])
    @require_role("hr")
    def hr_applications():
        """Tüm başvuruları listeler."""
        return _hr_application_list()

    @app.route("/hr/jobs/<int:job_id>/applications", methods=["GET"])
    @require_role("hr")
    def hr_job_applications(job_id):
        """Belirli bir ilanın başvurularını listeler."""
        try:
            job = get_hr_job(g.current_user.id, job_id)
        except JobServiceError:
            abort(404)
        return _hr_application_list(job)

    @app.route("/hr/applications/<int:application_id>", methods=["GET"])
    @require_role("hr")
    def hr_application_detail(application_id):
        """Başvuru ayrıntılarını ve işlem geçmişini gösterir."""
        try:
            application = get_hr_application(g.current_user.id, application_id)
            history = get_hr_application_history(g.current_user.id, application_id)
        except ApplicationServiceError:
            abort(404)
        candidate = db.session.get(User, application.candidate_id)
        job = db.session.get(JobPosting, application.job_posting_id)
        if candidate is None or job is None:
            abort(404)
        actor_ids = {h.changed_by for h in history}
        actors = {
            u.id: f"{u.first_name} {u.last_name}"
            for u in User.query.filter(User.id.in_(actor_ids)).all()
        } if actor_ids else {}
        interview = Interview.query.filter_by(application_id=application.id).one_or_none()
        response = make_response(render_template(
            "hr/application_detail.html", application=application,
            candidate=candidate, job=job, history=history, actors=actors,
            interview=interview, action_form=FlaskForm(),
            allowed_statuses=HR_STATUS_TRANSITIONS.get(application.status, frozenset()),
            hr_name=f"{g.current_user.first_name} {g.current_user.last_name}",
        ))
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/hr/applications/<int:application_id>/cv", methods=["GET"])
    @require_role("hr")
    def hr_application_cv(application_id):
        """Özel depolamadaki CV'yi yetkili İK kullanıcısına sunar."""
        try:
            application = get_hr_application(g.current_user.id, application_id)
        except ApplicationServiceError:
            abort(404)
        try:
            content = download_cv(application.cv_path)
        except CVServiceError:
            app.logger.warning("CV dosyası alınamadı.")
            abort(502, description="CV dosyası şu anda görüntülenemiyor.")
        response = send_file(
            BytesIO(content), mimetype="application/pdf", as_attachment=False,
            download_name=application.cv_original_name, conditional=False,
            etag=False, max_age=0,
        )
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.route("/hr/applications/<int:application_id>/status", methods=["POST"])
    @require_role("hr")
    def hr_application_status(application_id):
        """İzin verilen durum geçişini servis katmanında gerçekleştirir."""
        require_action_csrf()
        try:
            get_hr_application(g.current_user.id, application_id)
        except ApplicationServiceError:
            abort(404)
        try:
            update_hr_application_status(
                g.current_user.id, application_id, request.form.get("new_status", ""),
            )
        except ApplicationServiceError as error:
            flash(str(error), "error")
        else:
            flash("Başvuru durumu başarıyla güncellendi.", "success")
        return redirect(url_for(
            "hr_application_detail", application_id=application_id,
        ), code=303)

    # =========================================================
    # İK: MÜLAKAT YÖNETİMİ
    # =========================================================

    def _schedule_from_form():
        """Türkiye saatindeki form değerini UTC zamanına dönüştürür."""
        try:
            value = datetime.strptime(
                request.form.get("scheduled_at", ""), "%Y-%m-%dT%H:%M"
            )
        except ValueError as error:
            raise InterviewServiceError("Geçerli tarih ve saat giriniz.") from error
        try:
            local_zone = ZoneInfo("Europe/Istanbul")
        except ZoneInfoNotFoundError:
            local_zone = timezone(timedelta(hours=3))
        return value.replace(tzinfo=local_zone).astimezone(timezone.utc)

    @app.route("/hr/interviews", methods=["GET"])
    @require_role("hr")
    def hr_interviews():
        """İK mülakat listesini gösterir."""
        status = request.args.get("status") or None
        if status not in (None, "scheduled", "completed"):
            abort(400)
        interviews = list_hr_interviews(g.current_user.id, status=status)
        applications = {}
        candidates = {}
        jobs = {}
        for interview in interviews:
            application = db.session.get(Application, interview.application_id)
            if application is not None:
                applications[application.id] = application
                candidates[application.candidate_id] = db.session.get(
                    User, application.candidate_id
                )
                jobs[application.job_posting_id] = db.session.get(
                    JobPosting, application.job_posting_id
                )
        response = make_response(render_template(
            "hr/interviews.html", interviews=interviews,
            applications=applications, candidates=candidates, jobs=jobs,
            selected_status=status,
            hr_name=f"{g.current_user.first_name} {g.current_user.last_name}",
        ))
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/hr/interviews/<int:interview_id>", methods=["GET"])
    @require_role("hr")
    def hr_interview_detail(interview_id):
        """Mülakat ayrıntılarını ve değerlendirme formunu gösterir."""
        try:
            interview = get_hr_interview(g.current_user.id, interview_id)
            application = get_hr_application(
                g.current_user.id, interview.application_id
            )
        except (InterviewServiceError, ApplicationServiceError):
            abort(404)
        candidate = db.session.get(User, application.candidate_id)
        job = db.session.get(JobPosting, application.job_posting_id)
        if candidate is None or job is None:
            abort(404)
        planner = db.session.get(User, interview.created_by)
        planner_name = (
            f"{planner.first_name} {planner.last_name}"
            if planner else "Bilinmiyor"
        )
        evaluator_name = None
        if interview.status == "completed":
            history = get_hr_application_history(
                g.current_user.id, application.id
            )
            final_status = {"positive": "accepted", "negative": "rejected"}.get(
                interview.result
            )
            evaluation = next((
                row for row in history
                if row.old_status == "interview"
                and row.new_status == final_status
            ), None)
            evaluator = (
                db.session.get(User, evaluation.changed_by)
                if evaluation else None
            )
            evaluator_name = (
                f"{evaluator.first_name} {evaluator.last_name}"
                if evaluator else "Bilinmiyor"
            )
        scheduled_at = interview.scheduled_at
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=timezone.utc)
        interview_time_reached = datetime.now(timezone.utc) >= scheduled_at
        can_complete_interview = (
            interview.status == "scheduled"
            and application.status == "interview"
            and interview_time_reached
        )
        response = make_response(render_template(
            "hr/interview_detail.html", interview=interview,
            application=application, candidate=candidate, job=job,
            interview_time_reached=interview_time_reached,
            can_complete_interview=can_complete_interview,
            planner_name=planner_name,
            evaluator_name=evaluator_name,
            action_form=FlaskForm(),
            hr_name=f"{g.current_user.first_name} {g.current_user.last_name}",
        ))
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/hr/applications/<int:application_id>/interview", methods=["POST"])
    @require_role("hr")
    def hr_schedule_interview(application_id):
        """İncelenen başvuru için mülakat planlar."""
        require_action_csrf()
        try:
            get_hr_application(g.current_user.id, application_id)
        except ApplicationServiceError:
            abort(404)
        try:
            interview = schedule_interview(
                g.current_user.id, application_id,
                scheduled_at=_schedule_from_form(),
            )
        except InterviewServiceError as error:
            flash(str(error), "error")
            return redirect(url_for(
                "hr_application_detail", application_id=application_id
            ), code=303)
        flash("Mülakat başarıyla planlandı.", "success")
        return redirect(url_for(
            "hr_interview_detail", interview_id=interview.id
        ), code=303)

    @app.route("/hr/interviews/<int:interview_id>/reschedule", methods=["POST"])
    @require_role("hr")
    def hr_reschedule_interview(interview_id):
        """Mülakat tarihini günceller."""
        require_action_csrf()
        try:
            get_hr_interview(g.current_user.id, interview_id)
        except InterviewServiceError:
            abort(404)
        try:
            reschedule_interview(
                g.current_user.id, interview_id,
                scheduled_at=_schedule_from_form(),
            )
        except InterviewServiceError as error:
            flash(str(error), "error")
        else:
            flash("Mülakat tarihi güncellendi.", "success")
        return redirect(url_for(
            "hr_interview_detail", interview_id=interview_id
        ), code=303)

    @app.route("/hr/interviews/<int:interview_id>/complete", methods=["POST"])
    @require_role("hr")
    def hr_complete_interview(interview_id):
        """Mülakat sonucunu ve isteğe bağlı değerlendirme notunu kaydeder."""
        require_action_csrf()
        try:
            get_hr_interview(g.current_user.id, interview_id)
        except InterviewServiceError:
            abort(404)
        try:
            complete_interview(
                g.current_user.id, interview_id,
                result=request.form.get("result", ""),
                evaluation_note=request.form.get("evaluation_note"),
            )
        except InterviewServiceError as error:
            flash(str(error), "error")
        else:
            flash("Mülakat sonucu kaydedildi.", "success")
        return redirect(url_for(
            "hr_interview_detail", interview_id=interview_id
        ), code=303)

    # =========================================================
    # İK: RAPORLAMA VE CSV DIŞA AKTARMA
    # =========================================================

    def _report_job_id():
        """İsteğe bağlı ilan filtresini doğrular."""
        raw = request.args.get("job_id", "")
        if raw == "":
            return None
        try:
            job_id = int(raw)
        except ValueError:
            abort(400, description="Geçersiz ilan numarası.")
        if not 1 <= job_id <= 2147483647:
            abort(400, description="Geçersiz ilan numarası.")
        return job_id

    @app.route("/hr/reports", methods=["GET"])
    @require_role("hr")
    def hr_reports():
        """Şirket geneli veya seçilen ilana ait raporu gösterir."""
        job_id = _report_job_id()
        try:
            report = get_report(g.current_user.id, job_id=job_id)
        except ReportServiceError:
            abort(404)
        jobs = list_hr_jobs(g.current_user.id)
        response = make_response(render_template(
            "hr/reports.html", report=report, summary=report["summary"],
            rows=report["rows"], jobs=jobs, selected_job_id=job_id,
            status_labels=STATUS_LABELS,
            hr_name=f"{g.current_user.first_name} {g.current_user.last_name}",
        ))
        response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.route("/hr/reports/csv", methods=["GET"])
    @require_role("hr")
    def hr_reports_csv():
        """Seçilen raporu CSV dosyası olarak indirir."""
        job_id = _report_job_id()
        try:
            content = export_report_csv(g.current_user.id, job_id=job_id)
        except ReportServiceError:
            abort(404)
        filename = (
            f"ESE_ilan_{job_id}_raporu.csv" if job_id is not None
            else "ESE_sirket_geneli_rapor.csv"
        )
        response = send_file(
            BytesIO(content), mimetype="text/csv", as_attachment=True,
            download_name=filename, conditional=False, etag=False, max_age=0,
        )
        response.headers["Cache-Control"] = "private, no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    return app


# Flask uygulaması.
app = create_app()


if __name__ == "__main__":
    app.run(debug=True)