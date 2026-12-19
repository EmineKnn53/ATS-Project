"""ESE ATS IK basvuru servisi: izole SQLite testleri."""
from datetime import datetime

import pytest
from sqlalchemy.exc import IntegrityError
from app import create_app
from extensions import db
from models import ApplicationStatusHistory, User
from services.application_service import (
    ApplicationServiceError, create_application, list_hr_applications,
    get_hr_application, get_hr_application_history,
    update_hr_application_status,
)
from services.job_service import create_job, publish_job, close_job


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
                                         ("hr2", "Esra", "hr"),
                                         ("candidate", "Aday", "candidate"),
                                         ("other", "Fatma", "candidate")]]
        db.session.add_all(users)
        db.session.commit()
        try:
            yield dict(zip(("hr", "hr2", "candidate", "other"), [u.id for u in users]))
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


def test_empty_list(accounts):
    assert list_hr_applications(accounts["hr"]) == []


def test_list_and_sort(accounts):
    first = _apply(accounts)
    second = _apply(accounts, _job(accounts, "Java Developer"))
    first.applied_at = datetime(2020, 1, 1)
    second.applied_at = datetime(2020, 1, 2)
    db.session.commit()
    assert [a.id for a in list_hr_applications(accounts["hr"])] == [second.id, first.id]
    assert [a.id for a in list_hr_applications(accounts["hr"], sort="oldest")] == [first.id, second.id]


def test_sort_tie_breaker(accounts):
    first = _apply(accounts)
    second = _apply(accounts, _job(accounts, "Java Developer"))
    first.applied_at = second.applied_at = datetime(2020, 1, 1)
    db.session.commit()
    assert [a.id for a in list_hr_applications(accounts["hr"])] == [second.id, first.id]
    assert [a.id for a in list_hr_applications(accounts["hr"], sort="oldest")] == [first.id, second.id]


def test_combined_filters(accounts):
    job = _job(accounts)
    first = _apply(accounts, job)
    second = _apply(accounts, job, candidate=accounts["other"])
    third = _apply(accounts, _job(accounts, "Java Developer"))
    for a in (first, third):
        update_hr_application_status(accounts["hr"], a.id, "under_review")
    assert {a.id for a in list_hr_applications(accounts["hr"], job_id=job.id)} == {first.id, second.id}
    assert {a.id for a in list_hr_applications(accounts["hr"], status="under_review")} == {first.id, third.id}
    assert [a.id for a in list_hr_applications(accounts["hr"], job_id=job.id, status="under_review")] == [first.id]
    assert list_hr_applications(accounts["hr"], status="accepted") == []


@pytest.mark.parametrize("kwargs", [
    {"job_id": True}, {"job_id": "1"}, {"job_id": 0}, {"job_id": -1},
    {"job_id": 999999}, {"status": "invalid"}, {"status": 1},
    {"status": ""}, {"sort": "invalid"}, {"sort": None},
])
def test_invalid_filters(accounts, kwargs):
    with pytest.raises(ApplicationServiceError):
        list_hr_applications(accounts["hr"], **kwargs)


def test_shared_hr_access(accounts):
    a = _apply(accounts)
    assert get_hr_application(accounts["hr2"], a.id).id == a.id
    assert [row.id for row in list_hr_applications(accounts["hr2"])] == [a.id]


@pytest.mark.parametrize("actor", [True, "1", 0, -1, 999999, "candidate"])
def test_unauthorized_hr_operations(accounts, actor):
    a = _apply(accounts)
    actor = accounts[actor] if actor == "candidate" else actor
    for operation, args in (
        (list_hr_applications, ()), (get_hr_application, (a.id,)),
        (get_hr_application_history, (a.id,)),
        (update_hr_application_status, (a.id, "under_review")),
    ):
        with pytest.raises(ApplicationServiceError):
            operation(actor, *args)
    assert a.status == "received"
    assert ApplicationStatusHistory.query.count() == 1


@pytest.mark.parametrize("invalid_id", [True, "1", 0, -1, 999999])
def test_invalid_application_ids(accounts, invalid_id):
    for operation, args in (
        (get_hr_application, (invalid_id,)),
        (get_hr_application_history, (invalid_id,)),
        (update_hr_application_status, (invalid_id, "under_review")),
    ):
        with pytest.raises(ApplicationServiceError):
            operation(accounts["hr"], *args)


def test_transitions_and_actor_history(accounts):
    a = _apply(accounts)
    original_date = a.applied_at
    a.updated_at = datetime(2000, 1, 1)
    db.session.commit()
    assert update_hr_application_status(accounts["hr"], a.id, "under_review").status == "under_review"
    assert update_hr_application_status(accounts["hr2"], a.id, "rejected").status == "rejected"
    history = get_hr_application_history(accounts["hr"], a.id)
    assert [(h.old_status, h.new_status, h.changed_by) for h in history] == [
        ("under_review", "rejected", accounts["hr2"]),
        ("received", "under_review", accounts["hr"]),
        (None, "received", accounts["candidate"]),
    ]
    assert a.applied_at == original_date
    assert a.updated_at.year > 2000
    assert a.cv_path == "test/cv.pdf"
    assert a.cover_letter == "On yazi"


STATUSES = ("received", "under_review", "interview", "accepted", "rejected", "withdrawn")


@pytest.mark.parametrize("old,new", [
    (old, new) for old in STATUSES for new in STATUSES
    if (old, new) not in (("received", "under_review"), ("under_review", "rejected"))
])
def test_forbidden_transitions(accounts, old, new):
    a = _apply(accounts)
    # Isolate the transition rule from other services.
    a.status = old
    db.session.commit()
    with pytest.raises(ApplicationServiceError):
        update_hr_application_status(accounts["hr"], a.id, new)
    assert a.status == old
    assert ApplicationStatusHistory.query.count() == 1


@pytest.mark.parametrize("status", [None, True, 1, "", "unknown"])
def test_invalid_new_status(accounts, status):
    a = _apply(accounts)
    with pytest.raises(ApplicationServiceError):
        update_hr_application_status(accounts["hr"], a.id, status)
    assert a.status == "received"
    assert ApplicationStatusHistory.query.count() == 1


@pytest.mark.parametrize("check", ["status", "history"])
def test_hr_status_rollback(accounts, monkeypatch, check):
    a = _apply(accounts)
    application_id = a.id
    original_history = [(h.old_status, h.new_status, h.changed_by)
                        for h in get_hr_application_history(accounts["hr"], application_id)]

    def fail_commit():
        db.session.flush()
        raise IntegrityError("simulated commit failure", {}, RuntimeError("test"))

    with monkeypatch.context() as patch:
        patch.setattr(db.session, "commit", fail_commit)
        with pytest.raises(ApplicationServiceError, match="guncellenemedi"):
            update_hr_application_status(accounts["hr"], application_id, "under_review")

    db.session.expire_all()
    if check == "status":
        assert get_hr_application(accounts["hr"], application_id).status == "received"
    else:
        assert [(h.old_status, h.new_status, h.changed_by)
                for h in get_hr_application_history(accounts["hr"], application_id)] == original_history


def test_hr_lists_applications_after_job_closed(accounts):
    job = _job(accounts)
    a = _apply(accounts, job)
    close_job(accounts["hr"], job.id)
    assert [row.id for row in list_hr_applications(
        accounts["hr2"], job_id=job.id)] == [a.id]
    assert get_hr_application(accounts["hr2"], a.id).id == a.id


def test_hr_reviews_application_after_job_closed(accounts):
    job = _job(accounts)
    a = _apply(accounts, job)
    close_job(accounts["hr"], job.id)
    result = update_hr_application_status(accounts["hr2"], a.id, "under_review")
    assert result.status == "under_review"
    history = get_hr_application_history(accounts["hr"], a.id)
    assert len(history) == 2
    assert (history[0].old_status, history[0].new_status, history[0].changed_by) == (
        "received", "under_review", accounts["hr2"])