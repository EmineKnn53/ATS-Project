"""ESE ATS iş ilanı yönetimi servis katmanı.

İş kuralları burada uygulanır. HTML formları ve Flask rotaları bu servisi
kullanır; servis doğrudan HTTP yanıtı üretmez.
"""

from datetime import datetime, timezone

from sqlalchemy import delete, select

from extensions import db
from models import Application, JobPosting, JobStatusHistory, User


class JobServiceError(ValueError):
    """İş ilanı işlemi bir iş kuralını ihlal ettiğinde oluşan hata."""


WORK_TYPES = {"office", "remote", "hybrid"}
JOB_STATUSES = {"draft", "open", "closed"}
_UNSET = object()


def _now():
    """SQLite DateTime alanı için UTC zamanını döndürür."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _require_hr(hr_user_id):
    """İşlemi yapan kullanıcının İK yetkilisi olduğunu doğrular."""
    if isinstance(hr_user_id, bool) or not isinstance(hr_user_id, int):
        raise JobServiceError("Geçerli bir İK yetkilisi gereklidir.")

    user = db.session.get(User, hr_user_id)
    if user is None or user.role != "hr":
        raise JobServiceError("Bu işlemi yalnızca İK yetkilisi yapabilir.")
    return user


def _get_job(job_id):
    """İlanı getirir; bulunamıyorsa anlaşılır hata oluşturur."""
    if isinstance(job_id, bool) or not isinstance(job_id, int):
        raise JobServiceError("Geçersiz iş ilanı numarası.")

    job = db.session.get(JobPosting, job_id)
    if job is None:
        raise JobServiceError("İş ilanı bulunamadı.")
    return job


def _required_text(value, label, max_length=None):
    """Zorunlu metin alanını temizler ve uzunluğunu doğrular."""
    if not isinstance(value, str):
        raise JobServiceError(f"{label} zorunludur.")

    cleaned = value.strip()
    if not cleaned:
        raise JobServiceError(f"{label} boş bırakılamaz.")
    if max_length is not None and len(cleaned) > max_length:
        raise JobServiceError(f"{label} en fazla {max_length} karakter olabilir.")
    return cleaned


def _optional_text(value, label, max_length):
    """İsteğe bağlı metni temizler; boşsa None olarak kaydeder."""
    if value is None:
        return None
    if not isinstance(value, str):
        raise JobServiceError(f"{label} metin olmalıdır.")
    cleaned = value.strip()
    if len(cleaned) > max_length:
        raise JobServiceError(f"{label} en fazla {max_length} karakter olabilir.")
    return cleaned or None


def _validate_work_type(work_type):
    """Veritabanının kabul ettiği çalışma türlerini doğrular."""
    if not isinstance(work_type, str) or work_type not in WORK_TYPES:
        raise JobServiceError("Çalışma türü Ofisten, Uzaktan veya Hibrit olmalıdır.")
    return work_type


def _validated_fields(
    *, title, department, location, work_type,
    short_description, description, requirements,
):
    """İlan formundaki alanları veritabanı kısıtlarıyla uyumlu hâle getirir."""
    return {
        "title": _required_text(title, "Pozisyon adı", 150),
        "department": _required_text(department, "Departman", 100),
        "location": _required_text(location, "Konum", 150),
        "work_type": _validate_work_type(work_type),
        "short_description": _optional_text(
            short_description, "Kısa açıklama", 300
        ),
        "description": _required_text(description, "İş açıklaması"),
        "requirements": _required_text(requirements, "Aranan nitelikler"),
    }


def create_job(
    hr_user_id, *, title, department, location, work_type,
    description, requirements, short_description=None,
):
    """İK adına taslak ilan ve ilk durum geçmişi kaydını birlikte oluşturur."""
    hr = _require_hr(hr_user_id)
    fields = _validated_fields(
        title=title,
        department=department,
        location=location,
        work_type=work_type,
        short_description=short_description,
        description=description,
        requirements=requirements,
    )

    try:
        job = JobPosting(created_by=hr.id, status="draft", **fields)
        db.session.add(job)
        db.session.flush()
        db.session.add(
            JobStatusHistory(
                job_posting_id=job.id,
                old_status=None,
                new_status="draft",
                changed_by=hr.id,
            )
        )
        db.session.commit()
        return job
    except Exception:
        db.session.rollback()
        raise


def update_job(
    hr_user_id, job_id, *, title=_UNSET, department=_UNSET,
    location=_UNSET, work_type=_UNSET, short_description=_UNSET,
    description=_UNSET, requirements=_UNSET,
):
    """İlan alanlarını günceller; durum değişikliklerini bu işlemle yapmaz."""
    _require_hr(hr_user_id)
    job = _get_job(job_id)

    updates = {}
    text_limits = {"title": 150, "department": 100, "location": 150}
    labels = {
        "title": "Pozisyon adı",
        "department": "Departman",
        "location": "Konum",
        "description": "İş açıklaması",
        "requirements": "Aranan nitelikler",
    }
    inputs = {
        "title": title,
        "department": department,
        "location": location,
        "work_type": work_type,
        "short_description": short_description,
        "description": description,
        "requirements": requirements,
    }

    for field, value in inputs.items():
        if value is _UNSET:
            continue
        if field == "work_type":
            updates[field] = _validate_work_type(value)
        elif field == "short_description":
            updates[field] = _optional_text(value, "Kısa açıklama", 300)
        else:
            updates[field] = _required_text(
                value, labels[field], text_limits.get(field)
            )

    if not updates:
        return job

    try:
        for field, value in updates.items():
            setattr(job, field, value)
        job.updated_at = _now()
        db.session.commit()
        return job
    except Exception:
        db.session.rollback()
        raise


def _change_status(hr_user_id, job_id, expected_status, new_status):
    """İlan durumunu kontrol ederek değiştirir ve geçmişe işler."""
    hr = _require_hr(hr_user_id)
    job = _get_job(job_id)
    if job.status != expected_status:
        raise JobServiceError(
            f"Bu işlem yalnızca '{expected_status}' durumundaki ilanlarda yapılabilir."
        )

    try:
        job.status = new_status
        job.updated_at = _now()
        db.session.add(
            JobStatusHistory(
                job_posting_id=job.id,
                old_status=expected_status,
                new_status=new_status,
                changed_by=hr.id,
            )
        )
        db.session.commit()
        return job
    except Exception:
        db.session.rollback()
        raise


def publish_job(hr_user_id, job_id):
    """Taslak ilanı yayımlar (draft -> open)."""
    return _change_status(hr_user_id, job_id, "draft", "open")


def close_job(hr_user_id, job_id):
    """Açık ilanı kapatır (open -> closed); başvuruları silmez."""
    return _change_status(hr_user_id, job_id, "open", "closed")


def reopen_job(hr_user_id, job_id):
    """Kapatılmış ilanı yeniden açar (closed -> open)."""
    return _change_status(hr_user_id, job_id, "closed", "open")


def delete_draft_job(hr_user_id, job_id):
    """Yalnızca hiç yayımlanmamış, başvurusu olmayan taslağı siler."""
    _require_hr(hr_user_id)
    job = _get_job(job_id)

    if job.status != "draft":
        raise JobServiceError("Yalnızca taslak ilanlar silinebilir.")

    was_published = db.session.execute(
        select(JobStatusHistory.id).where(
            JobStatusHistory.job_posting_id == job.id,
            JobStatusHistory.new_status == "open",
        ).limit(1)
    ).scalar_one_or_none()
    if was_published is not None:
        raise JobServiceError("Daha önce yayımlanmış ilan silinemez.")

    has_application = db.session.execute(
        select(Application.id).where(
            Application.job_posting_id == job.id
        ).limit(1)
    ).scalar_one_or_none()
    if has_application is not None:
        raise JobServiceError("Başvurusu bulunan ilan silinemez.")

    try:
        # İlanın yalnızca ilk 'draft' geçmiş kaydı bulunabilir.
        db.session.execute(
            delete(JobStatusHistory).where(JobStatusHistory.job_posting_id == job.id)
        )
        db.session.delete(job)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise


def get_public_job(job_id):
    """Adaya yalnızca yayımlanmış/açık ilanı gösterir."""
    job = _get_job(job_id)
    if job.status != "open":
        raise JobServiceError("İş ilanı bulunamadı veya başvuruya kapalı.")
    return job


def list_open_jobs(search=None):
    """Açık ilanları listeler; isteğe bağlı pozisyon adı araması yapar."""
    stmt = select(JobPosting).where(JobPosting.status == "open")

    if search is not None:
        if not isinstance(search, str):
            raise JobServiceError("Arama metni geçersiz.")
        search = search.strip()
        if search:
            # Kullanıcının % ve _ karakterlerini SQL jokeri yapmasını önle.
            literal = search.replace("\\", "\\\\").replace("%", "\\%")
            literal = literal.replace("_", "\\_")
            stmt = stmt.where(JobPosting.title.ilike(f"%{literal}%", escape="\\"))

    stmt = stmt.order_by(JobPosting.created_at.desc(), JobPosting.id.desc())
    return db.session.execute(stmt).scalars().all()


def list_hr_jobs(hr_user_id, status=None):
    """İK yetkilisine bütün ilanları veya seçilen durumdakileri listeler."""
    _require_hr(hr_user_id)
    stmt = select(JobPosting)
    if status is not None:
        if not isinstance(status, str) or status not in JOB_STATUSES:
            raise JobServiceError("Geçersiz ilan durumu.")
        stmt = stmt.where(JobPosting.status == status)

    stmt = stmt.order_by(JobPosting.created_at.desc(), JobPosting.id.desc())
    return db.session.execute(stmt).scalars().all()


def get_hr_job(hr_user_id, job_id):
    """İK yetkilisine taslak, açık veya kapalı ilan detayını döndürür."""
    _require_hr(hr_user_id)
    return _get_job(job_id)


def list_job_status_history(hr_user_id, job_id):
    """İş ilanının durum geçişlerini İK yetkilisine kronolojik sıralar."""
    _require_hr(hr_user_id)
    _get_job(job_id)
    stmt = (
        select(JobStatusHistory)
        .where(JobStatusHistory.job_posting_id == job_id)
        .order_by(JobStatusHistory.changed_at, JobStatusHistory.id)
    )
    return db.session.execute(stmt).scalars().all()