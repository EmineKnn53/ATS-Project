"""ESE ATS mulakat yonetimi servis katmani."""

from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from extensions import db
from models import Application, ApplicationStatusHistory, Interview, User


class InterviewServiceError(ValueError):
    """Mulakat is kurali ihlali."""


def _require_hr(hr_id):
    if type(hr_id) is not int or hr_id <= 0:
        raise InterviewServiceError("Gecersiz IK numarasi.")
    user = db.session.get(User, hr_id)
    if user is None or user.role != "hr":
        raise InterviewServiceError("Bu islemi yalnizca IK yapabilir.")


def _utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _validate_schedule(scheduled_at):
    """UTC tarihini dogrular; timezone bilgisi yoksa UTC kabul eder."""
    if not isinstance(scheduled_at, datetime):
        raise InterviewServiceError("Mulakat tarihi ve saati zorunludur.")
    if scheduled_at.tzinfo is not None:
        scheduled_at = scheduled_at.astimezone(timezone.utc).replace(tzinfo=None)
    scheduled_at = scheduled_at.replace(second=0, microsecond=0)
    if scheduled_at <= _utc_now():
        raise InterviewServiceError("Mulakat gelecekte bir tarihte olmalidir.")
    return scheduled_at


def _application(application_id, *, lock=False):
    if type(application_id) is not int or application_id <= 0:
        raise InterviewServiceError("Gecersiz basvuru numarasi.")
    stmt = select(Application).where(Application.id == application_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    application = db.session.execute(stmt).scalar_one_or_none()
    if application is None:
        raise InterviewServiceError("Basvuru bulunamadi.")
    return application


def _interview(interview_id, *, lock=False):
    if type(interview_id) is not int or interview_id <= 0:
        raise InterviewServiceError("Gecersiz mulakat numarasi.")
    stmt = select(Interview).where(Interview.id == interview_id)
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    interview = db.session.execute(stmt).scalar_one_or_none()
    if interview is None:
        raise InterviewServiceError("Mulakat bulunamadi.")
    return interview


def _check_slot(scheduled_at, exclude_id=None):
    stmt = select(Interview.id).where(Interview.scheduled_at == scheduled_at)
    if exclude_id is not None:
        stmt = stmt.where(Interview.id != exclude_id)
    if db.session.execute(stmt).scalar_one_or_none() is not None:
        raise InterviewServiceError("Bu tarih ve saatte baska bir mulakat var.")


def _change_status(application, new_status, hr_id):
    db.session.add(ApplicationStatusHistory(
        application_id=application.id,
        old_status=application.status,
        new_status=new_status,
        changed_by=hr_id,
    ))
    application.status = new_status


def list_hr_interviews(hr_id, *, status=None):
    """Mulakatlari tarih sirasinda listeler."""
    _require_hr(hr_id)
    stmt = select(Interview)
    if status is not None:
        if status not in ("scheduled", "completed"):
            raise InterviewServiceError("Gecersiz mulakat durumu.")
        stmt = stmt.where(Interview.status == status)
    return db.session.execute(
        stmt.order_by(Interview.scheduled_at.asc(), Interview.id.asc())
    ).scalars().all()


def get_hr_interview(hr_id, interview_id):
    """IK icin mulakat detayini getirir."""
    _require_hr(hr_id)
    return _interview(interview_id)


def schedule_interview(hr_id, application_id, *, scheduled_at):
    """Mulakat ve basvuru durumunu tek transaction ile kaydeder."""
    try:
        _require_hr(hr_id)
        scheduled_at = _validate_schedule(scheduled_at)
        application = _application(application_id, lock=True)
        if application.status != "under_review":
            raise InterviewServiceError("Yalnizca incelenen basvurulara mulakat planlanabilir.")
        existing = db.session.execute(select(Interview.id).where(
            Interview.application_id == application.id
        )).scalar_one_or_none()
        if existing is not None:
            raise InterviewServiceError("Bu basvuruya zaten mulakat planlandi.")
        _check_slot(scheduled_at)
        interview = Interview(
            application_id=application.id,
            scheduled_at=scheduled_at,
            status="scheduled",
            created_by=hr_id,
        )
        db.session.add(interview)
        _change_status(application, "interview", hr_id)
        db.session.commit()
        return interview
    except IntegrityError as exc:
        db.session.rollback()
        raise InterviewServiceError("Mulakat kaydedilemedi. Tarih veya basvuru cakismasi olabilir.") from exc
    except Exception:
        db.session.rollback()
        raise


def reschedule_interview(hr_id, interview_id, *, scheduled_at):
    """Tamamlanmamis mulakatin tarihini gunceller."""
    try:
        _require_hr(hr_id)
        scheduled_at = _validate_schedule(scheduled_at)
        interview = _interview(interview_id, lock=True)
        application = _application(interview.application_id, lock=True)
        if interview.status != "scheduled" or application.status != "interview":
            raise InterviewServiceError("Bu mulakat duzenlenemez.")
        _check_slot(scheduled_at, exclude_id=interview.id)
        interview.scheduled_at = scheduled_at
        db.session.commit()
        return interview
    except IntegrityError as exc:
        db.session.rollback()
        raise InterviewServiceError("Mulakat tarihi guncellenemedi. Saat cakismasi olabilir.") from exc
    except Exception:
        db.session.rollback()
        raise


def complete_interview(hr_id, interview_id, *, result, evaluation_note=None):
    """Mulakati sonuclandirir ve basvuru gecmisini atomik kaydeder."""
    try:
        _require_hr(hr_id)
        if result not in ("positive", "negative"):
            raise InterviewServiceError("Gecerli bir mulakat sonucu seciniz.")
        if evaluation_note is not None:
            if not isinstance(evaluation_note, str):
                raise InterviewServiceError("Degerlendirme notu gecersiz.")
            evaluation_note = evaluation_note.strip() or None
        interview = _interview(interview_id, lock=True)
        application = _application(interview.application_id, lock=True)
        if interview.status != "scheduled" or application.status != "interview":
            raise InterviewServiceError("Bu mulakat sonuclandirilemez.")
        completed_at = _utc_now()
        scheduled_at = interview.scheduled_at
        if scheduled_at.tzinfo is not None:
            scheduled_at = scheduled_at.astimezone(timezone.utc).replace(
                tzinfo=None
            )
        if completed_at < scheduled_at:
            raise InterviewServiceError(
                "Mülakatın planlanan tarih ve saati gelmeden sonuç kaydedilemez."
            )
        interview.status = "completed"
        interview.result = result
        interview.evaluation_note = evaluation_note
        interview.completed_at = completed_at
        _change_status(application, "accepted" if result == "positive" else "rejected", hr_id)
        db.session.commit()
        return interview
    except IntegrityError as exc:
        db.session.rollback()
        raise InterviewServiceError("Mulakat sonucu kaydedilemedi.") from exc
    except Exception:
        db.session.rollback()
        raise