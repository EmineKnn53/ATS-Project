"""ESE ATS aday basvuru servisi: izole SQLite testleri."""
from datetime import datetime

import pytest
from sqlalchemy.exc import IntegrityError

from app import create_app
from extensions import db
from models import Application, ApplicationStatusHistory, User
from services.application_service import (
    ApplicationServiceError, create_application, has_application,
    validate_application_eligibility, list_candidate_applications,
    get_candidate_application, get_candidate_application_history,
    withdraw_application, update_candidate_application,
)
from services.job_service import create_job, publish_job, close_job, reopen_job


@pytest.fixture
def accounts():
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "WTF_CSRF_ENABLED": False,
    })
    with app.app_context():
        assert db.engine.url.database == ":memory:"
        db.create_all()
        users = [User(first_name=name, last_name="Test",
                      email=f"{key}@tests.example", password_hash="test_hash",
                      role=role)
                 for key, name, role in [("hr", "Sinem", "hr"),
                                         ("candidate", "Aday", "candidate"),
                                         ("other", "Fatma", "candidate")]]
        db.session.add_all(users)
        db.session.commit()
        try:
            yield dict(zip(("hr", "candidate", "other"), [u.id for u in users]))
        finally:
            db.session.remove()
            db.drop_all()


def _job(accounts, title="Python Developer", status="open"):
    job = create_job(accounts["hr"], title=title, department="BT",
                     location="Istanbul", work_type="hybrid",
                     short_description="Python", description="Web gelistirme",
                     requirements="Python ve SQL")
    if status != "draft":
        publish_job(accounts["hr"], job.id)
    if status == "closed":
        close_job(accounts["hr"], job.id)
    return job


def _apply(accounts, job=None, candidate=None, **overrides):
    if job is None:
        job = _job(accounts)
    fields = dict(cv_path="test/cv.pdf", cv_original_name="cv.pdf", cover_letter="On yazi")
    fields.update(overrides)
    return create_application(accounts["candidate"] if candidate is None else candidate,
                              job.id, **fields)


def _status(application, status):
    # IK durum servisi bu gorevin kapsaminda degildir.
    application.status = status
    db.session.commit()


def test_create_application_and_initial_history(accounts):
    job = _job(accounts)
    assert not has_application(accounts["candidate"], job.id)
    assert validate_application_eligibility(accounts["candidate"], job.id).id == job.id
    application = _apply(accounts, job)
    assert application.status == "received"
    assert application.candidate_id == accounts["candidate"]
    assert application.job_posting_id == job.id
    assert application.cv_path == "test/cv.pdf"
    assert application.cv_original_name == "cv.pdf"
    assert application.applied_at is not None
    assert has_application(accounts["candidate"], job.id)
    history = get_candidate_application_history(accounts["candidate"], application.id)
    assert [(h.old_status, h.new_status, h.changed_by) for h in history] == [(None, "received", accounts["candidate"])]


@pytest.mark.parametrize("letter", [None, "", "   "])
def test_optional_cover_letter(accounts, letter):
    assert _apply(accounts, cover_letter=letter).cover_letter is None


def test_create_strips_whitespace(accounts):
    a = _apply(accounts, cv_path=" test/cv.pdf ", cv_original_name=" CV.PDF ", cover_letter=" Metin ")
    assert (a.cv_path, a.cv_original_name, a.cover_letter) == ("test/cv.pdf", "CV.PDF", "Metin")


@pytest.mark.parametrize("field,value", [("cv_path", None), ("cv_path", " "), ("cv_path", 42), ("cv_path", "x"*501), ("cv_original_name", None), ("cv_original_name", ""), ("cv_original_name", "cv.docx"), ("cv_original_name", "x"*252+".pdf"), ("cover_letter", 42)])
def test_invalid_application_fields(accounts, field, value):
    with pytest.raises(ApplicationServiceError):
        _apply(accounts, **{field: value})
    assert Application.query.count() == 0
    assert ApplicationStatusHistory.query.count() == 0


@pytest.mark.parametrize("status", ["draft", "closed"])
def test_non_open_job_rejected(accounts, status):
    with pytest.raises(ApplicationServiceError):
        _apply(accounts, _job(accounts, status=status))
    assert Application.query.count() == 0


@pytest.mark.parametrize("job_id", [True, "1", 999999])
def test_invalid_job_id(accounts, job_id):
    with pytest.raises(ApplicationServiceError):
        validate_application_eligibility(accounts["candidate"], job_id)


@pytest.mark.parametrize("candidate", [True, "1", 999999])
def test_invalid_candidate(accounts, candidate):
    with pytest.raises(ApplicationServiceError):
        _apply(accounts, candidate=candidate)


def test_hr_cannot_apply(accounts):
    with pytest.raises(ApplicationServiceError):
        _apply(accounts, candidate=accounts["hr"])


def test_duplicate_application_rejected(accounts):
    job = _job(accounts)
    _apply(accounts, job)
    with pytest.raises(ApplicationServiceError):
        _apply(accounts, job)
    assert Application.query.count() == 1
    assert ApplicationStatusHistory.query.count() == 1


def test_withdrawn_application_cannot_reapply_even_after_reopen(accounts):
    job = _job(accounts)
    a = _apply(accounts, job)
    withdraw_application(accounts["candidate"], a.id)
    close_job(accounts["hr"], job.id)
    reopen_job(accounts["hr"], job.id)
    with pytest.raises(ApplicationServiceError):
        _apply(accounts, job)
    assert Application.query.count() == 1


def test_different_candidates_can_apply_to_same_job(accounts):
    job = _job(accounts)
    first = _apply(accounts, job)
    second = _apply(accounts, job, candidate=accounts["other"])
    assert first.id != second.id


def test_list_only_own_applications_newest_first(accounts):
    first = _apply(accounts)
    second = _apply(accounts, _job(accounts, "Java Developer"))
    _apply(accounts, _job(accounts, "SQL Developer"), candidate=accounts["other"])
    assert [a.id for a in list_candidate_applications(accounts["candidate"])] == [second.id, first.id]


def test_empty_application_list(accounts):
    assert list_candidate_applications(accounts["candidate"]) == []


def test_own_application_detail(accounts):
    a = _apply(accounts)
    assert get_candidate_application(accounts["candidate"], a.id).id == a.id


@pytest.mark.parametrize("operation", [get_candidate_application, get_candidate_application_history, withdraw_application])
def test_other_candidate_cannot_access_application(accounts, operation):
    a = _apply(accounts)
    with pytest.raises(ApplicationServiceError):
        operation(accounts["other"], a.id)
    assert a.status == "received"


@pytest.mark.parametrize("application_id", [True, "1", 0, -1, 999999])
def test_invalid_application_id(accounts, application_id):
    with pytest.raises(ApplicationServiceError):
        get_candidate_application(accounts["candidate"], application_id)


@pytest.mark.parametrize("status", ["received", "under_review"])
def test_withdraw_allowed_statuses(accounts, status):
    a = _apply(accounts)
    _status(a, status)
    a.updated_at = datetime(2000, 1, 1)
    db.session.commit()
    original_date = a.applied_at
    result = withdraw_application(accounts["candidate"], a.id)
    assert result.status == "withdrawn"
    assert result.cv_path == "test/cv.pdf"
    assert result.applied_at == original_date
    assert result.updated_at.year > 2000
    history = get_candidate_application_history(accounts["candidate"], a.id)
    assert len(history) == 2
    assert (history[0].old_status, history[0].new_status, history[0].changed_by) == (status, "withdrawn", accounts["candidate"])


@pytest.mark.parametrize("status", ["interview", "accepted", "rejected", "withdrawn"])
def test_withdraw_forbidden_statuses(accounts, status):
    a = _apply(accounts)
    _status(a, status)
    with pytest.raises(ApplicationServiceError):
        withdraw_application(accounts["candidate"], a.id)
    assert a.status == status
    assert ApplicationStatusHistory.query.count() == 1


def test_update_cover_letter_preserves_cv_status_and_date(accounts):
    a = _apply(accounts)
    a.updated_at = datetime(2000, 1, 1)
    db.session.commit()
    original_date = a.applied_at
    updated, old_path = update_candidate_application(accounts["candidate"], a.id, cover_letter=" Yeni metin ")
    assert updated.cover_letter == "Yeni metin"
    assert old_path is None
    assert updated.cv_path == "test/cv.pdf"
    assert updated.cv_original_name == "cv.pdf"
    assert updated.status == "received"
    assert updated.applied_at == original_date
    assert updated.updated_at.year > 2000
    assert ApplicationStatusHistory.query.count() == 1


@pytest.mark.parametrize("letter", [None, "", "  "])
def test_remove_cover_letter(accounts, letter):
    a = _apply(accounts)
    updated, old_path = update_candidate_application(accounts["candidate"], a.id, cover_letter=letter)
    assert updated.cover_letter is None
    assert old_path is None


def test_replace_cv_and_cover_letter(accounts):
    a = _apply(accounts)
    updated, old_path = update_candidate_application(accounts["candidate"], a.id, cover_letter="Yeni", cv_path="test/new.pdf", cv_original_name="new.pdf")
    assert old_path == "test/cv.pdf"
    assert (updated.cv_path, updated.cv_original_name, updated.cover_letter) == ("test/new.pdf", "new.pdf", "Yeni")
    assert ApplicationStatusHistory.query.count() == 1


@pytest.mark.parametrize("status", ["under_review", "interview", "accepted", "rejected", "withdrawn"])
def test_update_forbidden_statuses(accounts, status):
    a = _apply(accounts)
    _status(a, status)
    with pytest.raises(ApplicationServiceError):
        update_candidate_application(accounts["candidate"], a.id, cover_letter="Forbidden")
    assert a.cover_letter == "On yazi"
    assert a.status == status


@pytest.mark.parametrize("actor", ["other", "hr"])
def test_unauthorized_update(accounts, actor):
    a = _apply(accounts)
    with pytest.raises(ApplicationServiceError):
        update_candidate_application(accounts[actor], a.id, cover_letter="Forbidden")
    assert a.cover_letter == "On yazi"


@pytest.mark.parametrize("fields", [{"cv_path":"new.pdf"}, {"cv_original_name":"new.pdf"}, {"cv_path":"new.pdf", "cv_original_name":"new.txt"}, {"cv_path":" ", "cv_original_name":"new.pdf"}, {"cover_letter":42}])
def test_invalid_update_preserves_application(accounts, fields):
    a = _apply(accounts)
    values = {"cover_letter":"Yeni", **fields}
    with pytest.raises(ApplicationServiceError):
        update_candidate_application(accounts["candidate"], a.id, **values)
    assert (a.cv_path, a.cv_original_name, a.cover_letter) == ("test/cv.pdf", "cv.pdf", "On yazi")


def test_database_unique_candidate_job_constraint(accounts):
    a = _apply(accounts)
    db.session.add(Application(candidate_id=a.candidate_id, job_posting_id=a.job_posting_id, cv_path="test/duplicate.pdf", cv_original_name="duplicate.pdf", status="received"))
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
    assert Application.query.count() == 1


def test_first_application_after_reopening(accounts):
    job = _job(accounts, status="closed")
    reopen_job(accounts["hr"], job.id)
    assert _apply(accounts, job).status == "received"


@pytest.mark.parametrize("status", ["accepted", "rejected"])
def test_finalized_application_cannot_reapply(accounts, status):
    job = _job(accounts)
    a = _apply(accounts, job)
    _status(a, status)
    with pytest.raises(ApplicationServiceError):
        _apply(accounts, job)
    assert Application.query.count() == 1
    assert a.status == status


def test_closed_job_preserves_candidate_application(accounts):
    job = _job(accounts)
    a = _apply(accounts, job)
    close_job(accounts["hr"], job.id)
    assert get_candidate_application(accounts["candidate"], a.id).status == "received"
    assert [item.id for item in list_candidate_applications(accounts["candidate"])] == [a.id]
    assert len(get_candidate_application_history(accounts["candidate"], a.id)) == 1


@pytest.mark.parametrize("field,value", [("cv_path", "x" * 496 + ".pdf"),
                                         ("cv_original_name", "x" * 251 + ".pdf")])
def test_cv_maximum_valid_length(accounts, field, value):
    a = _apply(accounts, **{field: value})
    assert getattr(a, field) == value


def _fail_commit(monkeypatch):
    def fail():
        db.session.flush()
        raise IntegrityError("simulated commit failure", {}, Exception("test"))
    monkeypatch.setattr(db.session, "commit", fail)


def test_create_application_rolls_back_on_integrity_error(accounts, monkeypatch):
    job = _job(accounts)
    with monkeypatch.context() as patch:
        _fail_commit(patch)
        with pytest.raises(ApplicationServiceError, match="Basvuru kaydedilemedi"):
            _apply(accounts, job)
    assert Application.query.count() == 0
    assert ApplicationStatusHistory.query.count() == 0
    assert _apply(accounts, job).status == "received"


def test_update_application_rolls_back_on_integrity_error(accounts, monkeypatch):
    a = _apply(accounts)
    aid = a.id
    with monkeypatch.context() as patch:
        _fail_commit(patch)
        with pytest.raises(ApplicationServiceError, match="Basvuru guncellenemedi"):
            update_candidate_application(accounts["candidate"], aid,
                                         cover_letter="Yeni", cv_path="new.pdf",
                                         cv_original_name="new.pdf")
    db.session.expire_all()
    a = db.session.get(Application, aid)
    assert (a.cv_path, a.cv_original_name, a.cover_letter) == ("test/cv.pdf", "cv.pdf", "On yazi")
    assert ApplicationStatusHistory.query.count() == 1


def test_withdraw_application_rolls_back_on_integrity_error(accounts, monkeypatch):
    a = _apply(accounts)
    aid = a.id
    with monkeypatch.context() as patch:
        _fail_commit(patch)
        with pytest.raises(ApplicationServiceError, match="Basvuru geri cekilemedi"):
            withdraw_application(accounts["candidate"], aid)
    db.session.expire_all()
    assert db.session.get(Application, aid).status == "received"
    assert ApplicationStatusHistory.query.count() == 1


def test_same_cv_path_does_not_request_storage_deletion(accounts):
    a = _apply(accounts)
    updated, old_path = update_candidate_application(
        accounts["candidate"], a.id, cover_letter="Yeni",
        cv_path="test/cv.pdf", cv_original_name="renamed.pdf")
    assert old_path is None
    assert updated.cv_path == "test/cv.pdf"
    assert updated.cv_original_name == "renamed.pdf"
    assert ApplicationStatusHistory.query.count() == 1