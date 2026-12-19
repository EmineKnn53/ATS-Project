"""ESE ATS aday basvuru islemleri servis katmani."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from extensions import db
from models import (
    Application,
    ApplicationStatusHistory,
    JobPosting,
    User,
)


class ApplicationServiceError(ValueError):
    """Basvuru is kurali ihlal edildiginde olusan hata."""


def _require_candidate(candidate_id):
    """Kullanicinin aday rolunde oldugunu dogrular."""
    if isinstance(candidate_id, bool) or not isinstance(candidate_id, int):
        raise ApplicationServiceError("Gecersiz aday numarasi.")

    candidate = db.session.get(User, candidate_id)

    if candidate is None or candidate.role != "candidate":
        raise ApplicationServiceError(
            "Bu islemi yalnizca adaylar yapabilir."
        )

    return candidate


def _get_open_job(job_id):
    """Basvuru yapilabilecek acik ilani getirir."""
    if isinstance(job_id, bool) or not isinstance(job_id, int):
        raise ApplicationServiceError("Gecersiz ilan numarasi.")

    job = db.session.get(JobPosting, job_id)

    if job is None:
        raise ApplicationServiceError("Is ilani bulunamadi.")

    if job.status != "open":
        raise ApplicationServiceError(
            "Bu ilan basvuruya acik degildir."
        )

    return job


def has_application(candidate_id, job_id):
    """Adayin ilana daha once basvurup basvurmadigini kontrol eder."""
    _require_candidate(candidate_id)

    stmt = select(Application.id).where(
        Application.candidate_id == candidate_id,
        Application.job_posting_id == job_id,
    )

    return db.session.execute(stmt).scalar_one_or_none() is not None


def validate_application_eligibility(candidate_id, job_id):
    """Adayin yeni basvuru yapmaya uygunlugunu kontrol eder."""
    _require_candidate(candidate_id)
    job = _get_open_job(job_id)

    if has_application(candidate_id, job_id):
        raise ApplicationServiceError(
            "Bu ilana daha once basvuru yaptiniz."
        )

    return job


def create_application(
    candidate_id,
    job_id,
    *,
    cv_path,
    cv_original_name,
    cover_letter=None,
):
    """Yeni basvuru ve ilk durum gecmisi kaydini olusturur."""
    job = validate_application_eligibility(candidate_id, job_id)

    if not isinstance(cv_path, str) or not cv_path.strip():
        raise ApplicationServiceError("CV dosyasi zorunludur.")

    cv_path = cv_path.strip()

    if len(cv_path) > 500:
        raise ApplicationServiceError("CV dosya yolu cok uzun.")

    if not isinstance(cv_original_name, str):
        raise ApplicationServiceError("CV dosya adi gecersiz.")

    cv_original_name = cv_original_name.strip()

    if not cv_original_name or len(cv_original_name) > 255:
        raise ApplicationServiceError("CV dosya adi gecersiz.")

    if not cv_original_name.lower().endswith(".pdf"):
        raise ApplicationServiceError(
            "CV yalnizca PDF formatinda olabilir."
        )

    if cover_letter is not None:
        if not isinstance(cover_letter, str):
            raise ApplicationServiceError("On yazi gecersiz.")

        cover_letter = cover_letter.strip() or None

    try:
        application = Application(
            candidate_id=candidate_id,
            job_posting_id=job.id,
            cv_path=cv_path,
            cv_original_name=cv_original_name,
            cover_letter=cover_letter,
            status="received",
        )

        db.session.add(application)
        db.session.flush()

        history = ApplicationStatusHistory(
            application_id=application.id,
            old_status=None,
            new_status="received",
            changed_by=candidate_id,
        )

        db.session.add(history)
        db.session.commit()

        return application

    except IntegrityError as exc:
        db.session.rollback()

        if has_application(candidate_id, job_id):
            raise ApplicationServiceError(
                "Bu ilana daha once basvuru yaptiniz."
            ) from exc

        raise ApplicationServiceError(
            "Basvuru kaydedilemedi."
        ) from exc

    except Exception:
        db.session.rollback()
        raise


def list_candidate_applications(candidate_id):
    """Adayin kendi basvurularini yeniden eskiye listeler."""
    _require_candidate(candidate_id)

    stmt = (
        select(Application)
        .where(Application.candidate_id == candidate_id)
        .order_by(Application.applied_at.desc(), Application.id.desc())
    )

    return db.session.execute(stmt).scalars().all()


def get_candidate_application(candidate_id, application_id):
    """Yalnizca adaya ait basvuruyu getirir."""
    _require_candidate(candidate_id)

    if (
        isinstance(application_id, bool)
        or not isinstance(application_id, int)
        or application_id <= 0
    ):
        raise ApplicationServiceError("Gecersiz basvuru numarasi.")

    stmt = select(Application).where(
        Application.id == application_id,
        Application.candidate_id == candidate_id,
    )

    application = db.session.execute(stmt).scalar_one_or_none()

    if application is None:
        raise ApplicationServiceError("Basvuru bulunamadi.")

    return application


def get_candidate_application_history(candidate_id, application_id):
    """Adaya ait basvurunun durum gecmisini yeniden eskiye getirir."""
    application = get_candidate_application(candidate_id, application_id)

    stmt = (
        select(ApplicationStatusHistory)
        .where(ApplicationStatusHistory.application_id == application.id)
        .order_by(
            ApplicationStatusHistory.changed_at.desc(),
            ApplicationStatusHistory.id.desc(),
        )
    )

    return db.session.execute(stmt).scalars().all()


WITHDRAWABLE_STATUSES = frozenset({"received", "under_review"})


def withdraw_application(candidate_id, application_id):
    """Adayin uygun durumdaki basvurusunu gecmisiyle geri ceker."""
    try:
        _require_candidate(candidate_id)

        if (
            isinstance(application_id, bool)
            or not isinstance(application_id, int)
            or application_id <= 0
        ):
            raise ApplicationServiceError("Gecersiz basvuru numarasi.")

        stmt = (
            select(Application)
            .where(
                Application.id == application_id,
                Application.candidate_id == candidate_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        application = db.session.execute(stmt).scalar_one_or_none()

        if application is None:
            raise ApplicationServiceError("Basvuru bulunamadi.")

        old_status = application.status
        if old_status not in WITHDRAWABLE_STATUSES:
            raise ApplicationServiceError(
                "Bu durumdaki basvuru geri cekilemez."
            )

        application.status = "withdrawn"
        db.session.add(
            ApplicationStatusHistory(
                application_id=application.id,
                old_status=old_status,
                new_status="withdrawn",
                changed_by=candidate_id,
            )
        )
        db.session.commit()
        return application

    except IntegrityError as exc:
        db.session.rollback()
        raise ApplicationServiceError(
            "Basvuru geri cekilemedi."
        ) from exc

    except Exception:
        db.session.rollback()
        raise


def update_candidate_application(
    candidate_id,
    application_id,
    *,
    cover_letter,
    cv_path=None,
    cv_original_name=None,
):
    """Basvuruyu gunceller; (application, eski_cv_yolu) dondurur.

    Yeni CV yoksa eski_cv_yolu None olur. Depolama temizligi,
    basarili commit sonrasinda cagiran katmanin sorumlulugundadir.
    """
    try:
        _require_candidate(candidate_id)
        if (
            isinstance(application_id, bool)
            or not isinstance(application_id, int)
            or application_id <= 0
        ):
            raise ApplicationServiceError("Gecersiz basvuru numarasi.")

        if cover_letter is not None:
            if not isinstance(cover_letter, str):
                raise ApplicationServiceError("On yazi gecersiz.")
            cover_letter = cover_letter.strip() or None

        replace_cv = cv_path is not None or cv_original_name is not None
        if replace_cv:
            if not isinstance(cv_path, str) or not cv_path.strip():
                raise ApplicationServiceError("CV dosya yolu gecersiz.")
            cv_path = cv_path.strip()
            if len(cv_path) > 500:
                raise ApplicationServiceError("CV dosya yolu cok uzun.")
            if not isinstance(cv_original_name, str):
                raise ApplicationServiceError("CV dosya adi gecersiz.")
            cv_original_name = cv_original_name.strip()
            if not cv_original_name or len(cv_original_name) > 255:
                raise ApplicationServiceError("CV dosya adi gecersiz.")
            if not cv_original_name.lower().endswith(".pdf"):
                raise ApplicationServiceError("CV yalnizca PDF formatinda olabilir.")

        stmt = (
            select(Application)
            .where(
                Application.id == application_id,
                Application.candidate_id == candidate_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        application = db.session.execute(stmt).scalar_one_or_none()
        if application is None:
            raise ApplicationServiceError("Basvuru bulunamadi.")
        if application.status != "received":
            raise ApplicationServiceError(
                "Yalnizca basvuru alindi durumundaki basvurular guncellenebilir."
            )

        old_cv_path = None
        if replace_cv:
            if application.cv_path != cv_path:
                old_cv_path = application.cv_path
            application.cv_path = cv_path
            application.cv_original_name = cv_original_name
        application.cover_letter = cover_letter
        db.session.commit()
        return application, old_cv_path

    except IntegrityError as exc:
        db.session.rollback()
        raise ApplicationServiceError("Basvuru guncellenemedi.") from exc
    except Exception:
        db.session.rollback()
        raise

# ============================================================
# IK BASVURU YONETIMI
# ============================================================

APPLICATION_STATUSES = frozenset({
    "received", "under_review", "interview", "accepted", "rejected",
    "withdrawn",
})

HR_STATUS_TRANSITIONS = {
    "received": frozenset({"under_review"}),
    "under_review": frozenset({"rejected"}),
}


def _require_hr(hr_id):
    """Kullanicinin IK rolunde oldugunu dogrular."""
    if type(hr_id) is not int or hr_id <= 0:
        raise ApplicationServiceError("Gecersiz IK numarasi.")
    user = db.session.get(User, hr_id)
    if user is None or user.role != "hr":
        raise ApplicationServiceError("Bu islemi yalnizca IK yapabilir.")
    return user


def list_hr_applications(hr_id, *, job_id=None, status=None, sort="newest"):
    """IK icin basvurulari filtreler ve tarih sirasinda getirir."""
    _require_hr(hr_id)
    stmt = select(Application)
    if job_id is not None:
        if type(job_id) is not int or job_id <= 0:
            raise ApplicationServiceError("Gecersiz ilan numarasi.")
        if db.session.get(JobPosting, job_id) is None:
            raise ApplicationServiceError("Is ilani bulunamadi.")
        stmt = stmt.where(Application.job_posting_id == job_id)
    if status is not None:
        if not isinstance(status, str) or status not in APPLICATION_STATUSES:
            raise ApplicationServiceError("Gecersiz basvuru durumu.")
        stmt = stmt.where(Application.status == status)
    if sort == "newest":
        stmt = stmt.order_by(Application.applied_at.desc(), Application.id.desc())
    elif sort == "oldest":
        stmt = stmt.order_by(Application.applied_at.asc(), Application.id.asc())
    else:
        raise ApplicationServiceError("Gecersiz siralama secenegi.")
    return db.session.execute(stmt).scalars().all()


def get_hr_application(hr_id, application_id):
    """IK yetkilisine herhangi bir basvurunun detayini getirir."""
    _require_hr(hr_id)
    if type(application_id) is not int or application_id <= 0:
        raise ApplicationServiceError("Gecersiz basvuru numarasi.")
    application = db.session.get(Application, application_id)
    if application is None:
        raise ApplicationServiceError("Basvuru bulunamadi.")
    return application


def get_hr_application_history(hr_id, application_id):
    """Basvurunun durum gecmisini yeniden eskiye getirir."""
    application = get_hr_application(hr_id, application_id)
    stmt = (
        select(ApplicationStatusHistory)
        .where(ApplicationStatusHistory.application_id == application.id)
        .order_by(
            ApplicationStatusHistory.changed_at.desc(),
            ApplicationStatusHistory.id.desc(),
        )
    )
    return db.session.execute(stmt).scalars().all()


def update_hr_application_status(hr_id, application_id, new_status):
    """Izinli IK durum gecisini ve gecmis kaydini atomik olarak kaydeder."""
    try:
        _require_hr(hr_id)
        if type(application_id) is not int or application_id <= 0:
            raise ApplicationServiceError("Gecersiz basvuru numarasi.")
        if not isinstance(new_status, str) or new_status not in APPLICATION_STATUSES:
            raise ApplicationServiceError("Gecersiz basvuru durumu.")
        stmt = (
            select(Application)
            .where(Application.id == application_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        application = db.session.execute(stmt).scalar_one_or_none()
        if application is None:
            raise ApplicationServiceError("Basvuru bulunamadi.")
        old_status = application.status
        if new_status not in HR_STATUS_TRANSITIONS.get(old_status, frozenset()):
            raise ApplicationServiceError("Bu durum gecisine izin verilmez.")
        application.status = new_status
        db.session.add(ApplicationStatusHistory(
            application_id=application.id,
            old_status=old_status,
            new_status=new_status,
            changed_by=hr_id,
        ))
        db.session.commit()
        return application
    except IntegrityError as exc:
        db.session.rollback()
        raise ApplicationServiceError("Basvuru durumu guncellenemedi.") from exc
    except Exception:
        db.session.rollback()
        raise