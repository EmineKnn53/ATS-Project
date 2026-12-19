"""ESE ATS mulakat servisi: izole SQLite testleri."""
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from extensions import db
from models import Interview, User
from services import interview_service as service
from services.application_service import (
    create_application, get_hr_application_history,
    update_hr_application_status,
)
from services.job_service import create_job, publish_job

NOW = datetime(2030, 1, 1, 10, 0)
SLOT = NOW + timedelta(hours=1)


@pytest.fixture
def accounts(monkeypatch):
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        "SQLALCHEMY_TRACK_MODIFICATIONS": False,
        "WTF_CSRF_ENABLED": False,
    })
    monkeypatch.setattr(service, "_utc_now", lambda: NOW)
    with app.app_context():
        assert db.engine.url.database == ":memory:"
        db.create_all()
        try:
            users = [User(first_name=key, last_name="Test",
                          email=f"{key}@tests.example", password_hash="test_hash",
                          role=role)
                     for key, role in [("hr", "hr"), ("other_hr", "hr"),
                                       ("candidate", "candidate")]]
            db.session.add_all(users)
            db.session.commit()
            yield dict(zip(("hr", "other_hr", "candidate"),
                           [u.id for u in users]))
        finally:
            db.session.remove()
            db.drop_all()


def _application(accounts, title="Python Developer", status="under_review"):
    job = create_job(accounts["hr"], title=title, department="BT",
                     location="Istanbul", work_type="hybrid",
                     short_description="Python", description="Web gelistirme",
                     requirements="Python ve SQL")
    publish_job(accounts["hr"], job.id)
    application = create_application(accounts["candidate"], job.id,
                                     cv_path="test/cv.pdf",
                                     cv_original_name="cv.pdf")
    if status == "under_review":
        update_hr_application_status(accounts["hr"], application.id, status)
    elif status != "received":
        # Olumsuz senaryolar icin kontrollu test verisi.
        application.status = status
        db.session.commit()
    return application


def _schedule(accounts, application=None, slot=SLOT):
    if application is None:
        application = _application(accounts)
    return service.schedule_interview(accounts["hr"], application.id,
                                      scheduled_at=slot)


def _history(accounts, application):
    return [(h.old_status, h.new_status, h.changed_by)
            for h in get_hr_application_history(accounts["hr"], application.id)]


def test_schedule_and_history(accounts):
    a = _application(accounts)
    i = _schedule(accounts, a)
    assert (i.application_id, i.scheduled_at, i.status, i.created_by) == (
        a.id, SLOT, "scheduled", accounts["hr"])
    assert i.result is None and i.completed_at is None
    assert a.status == "interview"
    assert _history(accounts, a)[0] == ("under_review", "interview", accounts["hr"])
    assert len(_history(accounts, a)) == 3


@pytest.mark.parametrize("value", [None, "2030-01-01", 42, NOW,
                                  NOW - timedelta(minutes=1),
                                  NOW + timedelta(seconds=30)])
def test_invalid_schedule(accounts, value):
    a = _application(accounts)
    before = _history(accounts, a)
    with pytest.raises(service.InterviewServiceError):
        _schedule(accounts, a, value)
    assert a.status == "under_review"
    assert Interview.query.count() == 0
    assert _history(accounts, a) == before


def test_timezone_and_minute_normalization(accounts):
    local = datetime(2030, 1, 1, 14, 0, 45,
                     tzinfo=timezone(timedelta(hours=3)))
    assert _schedule(accounts, slot=local).scheduled_at == SLOT


@pytest.mark.parametrize("status", ["received", "interview", "accepted",
                                   "rejected", "withdrawn"])
def test_schedule_forbidden_status(accounts, status):
    a = _application(accounts, status=status)
    before = _history(accounts, a)
    with pytest.raises(service.InterviewServiceError):
        _schedule(accounts, a)
    assert a.status == status
    assert Interview.query.count() == 0
    assert _history(accounts, a) == before


def test_duplicate_application(accounts):
    a = _application(accounts)
    _schedule(accounts, a)
    before = _history(accounts, a)
    with pytest.raises(service.InterviewServiceError):
        _schedule(accounts, a, SLOT + timedelta(hours=1))
    assert Interview.query.count() == 1
    assert _history(accounts, a) == before


def test_slot_collision(accounts):
    _schedule(accounts)
    a = _application(accounts, "Java Developer")
    before = _history(accounts, a)
    with pytest.raises(service.InterviewServiceError):
        _schedule(accounts, a, SLOT + timedelta(seconds=20))
    assert a.status == "under_review"
    assert Interview.query.count() == 1
    assert _history(accounts, a) == before


def test_adjacent_minutes_allowed(accounts):
    first = _schedule(accounts)
    second = _schedule(accounts, _application(accounts, "Java Developer"),
                       SLOT + timedelta(minutes=1))
    assert first.id != second.id


def test_reschedule_preserves_creator_and_history(accounts):
    a = _application(accounts)
    i = _schedule(accounts, a)
    before = _history(accounts, a)
    new_slot = SLOT + timedelta(hours=2)
    updated = service.reschedule_interview(accounts["other_hr"], i.id,
                                           scheduled_at=new_slot)
    assert updated.scheduled_at == new_slot
    assert updated.created_by == accounts["hr"]
    assert a.status == "interview"
    assert _history(accounts, a) == before


def test_reschedule_same_slot(accounts):
    i = _schedule(accounts)
    assert service.reschedule_interview(accounts["hr"], i.id,
                                        scheduled_at=SLOT).scheduled_at == SLOT


def test_reschedule_collision(accounts):
    i = _schedule(accounts)
    second = _schedule(accounts, _application(accounts, "Java Developer"),
                       SLOT + timedelta(hours=1))
    with pytest.raises(service.InterviewServiceError):
        service.reschedule_interview(accounts["hr"], second.id,
                                     scheduled_at=i.scheduled_at)
    assert second.scheduled_at == SLOT + timedelta(hours=1)


@pytest.mark.parametrize("value", [None, "invalid", NOW, NOW - timedelta(days=1)])
def test_reschedule_invalid_time(accounts, value):
    i = _schedule(accounts)
    with pytest.raises(service.InterviewServiceError):
        service.reschedule_interview(accounts["hr"], i.id, scheduled_at=value)
    assert i.scheduled_at == SLOT


@pytest.mark.parametrize("result", ["positive", "negative"])
def test_early_completion_blocked(accounts, monkeypatch, result):
    a = _application(accounts)
    i = _schedule(accounts, a)
    before = _history(accounts, a)
    monkeypatch.setattr(service, "_utc_now", lambda: SLOT - timedelta(seconds=1))
    with pytest.raises(service.InterviewServiceError):
        service.complete_interview(accounts["hr"], i.id, result=result,
                                   evaluation_note="Not")
    assert (i.status, i.result, i.completed_at, i.evaluation_note) == (
        "scheduled", None, None, None)
    assert a.status == "interview"
    assert _history(accounts, a) == before


@pytest.mark.parametrize("result,status", [("positive", "accepted"),
                                           ("negative", "rejected")])
@pytest.mark.parametrize("delay", [0, 60])
def test_completion_and_different_hr(accounts, monkeypatch, result, status, delay):
    a = _application(accounts)
    i = _schedule(accounts, a)
    completed = SLOT + timedelta(seconds=delay)
    monkeypatch.setattr(service, "_utc_now", lambda: completed)
    service.complete_interview(accounts["other_hr"], i.id, result=result,
                               evaluation_note="  Teknik not  ")
    assert (i.status, i.result, i.evaluation_note, i.completed_at) == (
        "completed", result, "Teknik not", completed)
    assert i.created_by == accounts["hr"]
    assert a.status == status
    assert _history(accounts, a)[0] == ("interview", status, accounts["other_hr"])
    assert len(_history(accounts, a)) == 4


@pytest.mark.parametrize("note", [None, "", "   "])
def test_optional_note(accounts, monkeypatch, note):
    i = _schedule(accounts)
    monkeypatch.setattr(service, "_utc_now", lambda: SLOT)
    assert service.complete_interview(accounts["hr"], i.id, result="positive",
                                      evaluation_note=note).evaluation_note is None


@pytest.mark.parametrize("result", [None, "", "accepted", 42])
def test_invalid_result(accounts, monkeypatch, result):
    i = _schedule(accounts)
    monkeypatch.setattr(service, "_utc_now", lambda: SLOT)
    with pytest.raises(service.InterviewServiceError):
        service.complete_interview(accounts["hr"], i.id, result=result)
    assert i.status == "scheduled"


def test_invalid_note(accounts, monkeypatch):
    i = _schedule(accounts)
    monkeypatch.setattr(service, "_utc_now", lambda: SLOT)
    with pytest.raises(service.InterviewServiceError):
        service.complete_interview(accounts["hr"], i.id, result="positive",
                                   evaluation_note=42)
    assert i.status == "scheduled"


def test_completed_interview_immutable(accounts, monkeypatch):
    a = _application(accounts)
    i = _schedule(accounts, a)
    monkeypatch.setattr(service, "_utc_now", lambda: SLOT)
    service.complete_interview(accounts["hr"], i.id, result="negative",
                               evaluation_note="Original")
    before = _history(accounts, a)
    with pytest.raises(service.InterviewServiceError):
        service.complete_interview(accounts["other_hr"], i.id, result="positive")
    with pytest.raises(service.InterviewServiceError):
        service.reschedule_interview(accounts["hr"], i.id,
                                     scheduled_at=SLOT + timedelta(hours=1))
    assert (i.result, i.evaluation_note, i.scheduled_at) == ("negative", "Original", SLOT)
    assert a.status == "rejected"
    assert _history(accounts, a) == before


def test_list_empty(accounts):
    assert service.list_hr_interviews(accounts["hr"]) == []


def test_list_order_filters_and_shared_access(accounts, monkeypatch):
    later = _schedule(accounts, slot=SLOT + timedelta(hours=1))
    earlier = _schedule(accounts, _application(accounts, "Java Developer"))
    monkeypatch.setattr(service, "_utc_now", lambda: SLOT)
    service.complete_interview(accounts["hr"], earlier.id, result="positive")
    hr = accounts["other_hr"]
    assert [i.id for i in service.list_hr_interviews(hr)] == [earlier.id, later.id]
    assert [i.id for i in service.list_hr_interviews(hr, status="scheduled")] == [later.id]
    assert [i.id for i in service.list_hr_interviews(hr, status="completed")] == [earlier.id]
    assert service.get_hr_interview(hr, earlier.id).id == earlier.id


@pytest.mark.parametrize("status", ["", "accepted", 42])
def test_invalid_filter(accounts, status):
    with pytest.raises(service.InterviewServiceError):
        service.list_hr_interviews(accounts["hr"], status=status)


@pytest.mark.parametrize("bad_id", [True, "1", 0, -1, 999999])
def test_invalid_interview_id(accounts, bad_id):
    with pytest.raises(service.InterviewServiceError):
        service.get_hr_interview(accounts["hr"], bad_id)


@pytest.mark.parametrize("bad_id", [True, "1", 0, -1, 999999])
def test_invalid_application_id(accounts, bad_id):
    with pytest.raises(service.InterviewServiceError):
        service.schedule_interview(accounts["hr"], bad_id, scheduled_at=SLOT)


@pytest.mark.parametrize("operation", ["list", "detail", "schedule", "reschedule", "complete"])
def test_candidate_cannot_manage_interviews(accounts, operation):
    a = _application(accounts)
    i = _schedule(accounts, a)
    actor = accounts["candidate"]
    calls = {
        "list": lambda: service.list_hr_interviews(actor),
        "detail": lambda: service.get_hr_interview(actor, i.id),
        "schedule": lambda: service.schedule_interview(actor, a.id, scheduled_at=SLOT),
        "reschedule": lambda: service.reschedule_interview(actor, i.id, scheduled_at=SLOT),
        "complete": lambda: service.complete_interview(actor, i.id, result="positive"),
    }
    with pytest.raises(service.InterviewServiceError, match="yalnizca IK"):
        calls[operation]()
    assert i.status == "scheduled"


@pytest.mark.parametrize("actor", [True, "1", 0, -1, 999999])
def test_invalid_hr(accounts, actor):
    with pytest.raises(service.InterviewServiceError):
        service.list_hr_interviews(actor)