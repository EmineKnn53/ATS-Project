"""ESE ATS is ilani servisinin otomatik testleri.

Bu testler bagimsiz, gecici SQLite bellegi kullanir; gercek ats.db dosyasini
degistirmez. Dosyayi tests/test_job_service.py konumuna kopyalayin.
"""

import json

import pytest

from app import create_app
from extensions import db
from models import Application, JobEditHistory, JobPosting, JobStatusHistory, User
from services.job_service import (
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


@pytest.fixture
def accounts():
    """Her test icin ayri bir SQLite bellek veritabani ve iki kullanici acar."""
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
            "SQLALCHEMY_TRACK_MODIFICATIONS": False,
            "WTF_CSRF_ENABLED": False,
        }
    )

    with app.app_context():
        db.create_all()
        hr = User(
            first_name="Sinem",
            last_name="Test",
            email="sinem@tests.example",
            password_hash="test_hash",
            role="hr",
        )
        candidate = User(
            first_name="Aday",
            last_name="Test",
            email="aday@tests.example",
            password_hash="test_hash",
            role="candidate",
        )
        db.session.add_all([hr, candidate])
        db.session.commit()
        yield {"hr_id": hr.id, "candidate_id": candidate.id}
        db.session.remove()
        db.drop_all()


def _job_fields(**overrides):
    """Gecerli is ilani verilerini olusturur."""
    fields = {
        "title": "Yazilim Gelistirici",
        "department": "Bilgi Teknolojileri",
        "location": "Istanbul",
        "work_type": "hybrid",
        "short_description": "Python gelistirme",
        "description": "Web uygulamalari gelistirme",
        "requirements": "Python ve SQL bilgisi",
    }
    fields.update(overrides)
    return fields


def _new_job(hr_id, **overrides):
    return create_job(hr_id, **_job_fields(**overrides))


def test_create_job_initial_status_and_history(accounts):
    """Yeni is ilani taslak olusturulur ve ilk gecmis kaydi eklenir."""
    job = _new_job(accounts["hr_id"])
    histories = list_job_status_history(accounts["hr_id"], job.id)

    assert job.status == "draft"
    assert job.created_by == accounts["hr_id"]
    assert len(histories) == 1
    assert histories[0].old_status is None
    assert histories[0].new_status == "draft"
    assert histories[0].changed_by == accounts["hr_id"]


def test_create_job_strips_whitespace(accounts):
    job = _new_job(
        accounts["hr_id"],
        title="  Yazilim Gelistirici  ",
        department="  Ar-Ge  ",
        location="  Istanbul  ",
        short_description="  Aciklama  ",
        description="  Is tanimi  ",
        requirements="  Aranan nitelikler  ",
    )
    assert job.title == "Yazilim Gelistirici"
    assert job.department == "Ar-Ge"
    assert job.location == "Istanbul"
    assert job.short_description == "Aciklama"
    assert job.description == "Is tanimi"
    assert job.requirements == "Aranan nitelikler"


def test_optional_short_description_can_be_empty(accounts):
    job = _new_job(accounts["hr_id"], short_description="   ")
    assert job.short_description is None


@pytest.mark.parametrize(
    "field, value",
    [
        ("title", ""),
        ("department", "  "),
        ("location", ""),
        ("description", "  "),
        ("requirements", ""),
    ],
)
def test_required_fields_cannot_be_empty(accounts, field, value):
    with pytest.raises(JobServiceError):
        _new_job(accounts["hr_id"], **{field: value})
    assert db.session.query(JobPosting).count() == 0


@pytest.mark.parametrize("value", ["", "home", "Hybrid", None])
def test_invalid_work_types_are_rejected(accounts, value):
    with pytest.raises(JobServiceError):
        _new_job(accounts["hr_id"], work_type=value)


@pytest.mark.parametrize(
    "field, value",
    [
        ("title", "a" * 151),
        ("department", "a" * 101),
        ("location", "a" * 151),
        ("short_description", "a" * 301),
    ],
)
def test_field_maximum_lengths(accounts, field, value):
    with pytest.raises(JobServiceError):
        _new_job(accounts["hr_id"], **{field: value})


def test_candidate_cannot_create_job(accounts):
    with pytest.raises(JobServiceError):
        _new_job(accounts["candidate_id"])


def test_missing_hr_cannot_create_job(accounts):
    with pytest.raises(JobServiceError):
        _new_job(999999)


def test_draft_is_not_visible_to_candidate(accounts):
    job = _new_job(accounts["hr_id"])
    assert list_open_jobs() == []
    with pytest.raises(JobServiceError):
        get_public_job(job.id)


def test_published_job_is_visible_to_candidate(accounts):
    job = _new_job(accounts["hr_id"])
    publish_job(accounts["hr_id"], job.id)
    assert get_public_job(job.id).id == job.id
    assert [item.id for item in list_open_jobs()] == [job.id]


def test_publish_and_close_update_history(accounts):
    job = _new_job(accounts["hr_id"])
    publish_job(accounts["hr_id"], job.id)
    close_job(accounts["hr_id"], job.id)
    history = list_job_status_history(accounts["hr_id"], job.id)
    assert [(h.old_status, h.new_status) for h in history] == [
        (None, "draft"),
        ("draft", "open"),
        ("open", "closed"),
    ]


def test_closed_job_is_hidden_from_candidate(accounts):
    job = _new_job(accounts["hr_id"])
    publish_job(accounts["hr_id"], job.id)
    close_job(accounts["hr_id"], job.id)
    assert list_open_jobs() == []
    with pytest.raises(JobServiceError):
        get_public_job(job.id)


def test_reopen_preserves_status_history(accounts):
    job = _new_job(accounts["hr_id"])
    publish_job(accounts["hr_id"], job.id)
    close_job(accounts["hr_id"], job.id)
    reopened = reopen_job(accounts["hr_id"], job.id)
    assert reopened.status == "open"
    assert [h.new_status for h in list_job_status_history(accounts["hr_id"], job.id)] == [
        "draft", "open", "closed", "open"
    ]


def test_cannot_publish_an_already_open_job(accounts):
    job = _new_job(accounts["hr_id"])
    publish_job(accounts["hr_id"], job.id)
    with pytest.raises(JobServiceError):
        publish_job(accounts["hr_id"], job.id)


def test_cannot_close_a_draft_job(accounts):
    job = _new_job(accounts["hr_id"])
    with pytest.raises(JobServiceError):
        close_job(accounts["hr_id"], job.id)


def test_cannot_reopen_an_open_job(accounts):
    job = _new_job(accounts["hr_id"])
    publish_job(accounts["hr_id"], job.id)
    with pytest.raises(JobServiceError):
        reopen_job(accounts["hr_id"], job.id)


def test_update_job_changes_only_selected_fields(accounts):
    job = _new_job(accounts["hr_id"])
    updated = update_job(accounts["hr_id"], job.id, title="  Backend Developer ")
    assert updated.title == "Backend Developer"
    assert updated.department == "Bilgi Teknolojileri"
    assert updated.status == "draft"
    assert len(list_job_status_history(accounts["hr_id"], job.id)) == 1


def test_update_job_can_remove_optional_description(accounts):
    job = _new_job(accounts["hr_id"])
    updated = update_job(accounts["hr_id"], job.id, short_description="   ")
    assert updated.short_description is None


def test_update_rejects_invalid_content_without_changing_job(accounts):
    job = _new_job(accounts["hr_id"])
    with pytest.raises(JobServiceError):
        update_job(accounts["hr_id"], job.id, title="")
    db.session.expire_all()
    assert db.session.get(JobPosting, job.id).title == "Yazilim Gelistirici"


def test_update_rejects_invalid_work_type(accounts):
    job = _new_job(accounts["hr_id"])
    with pytest.raises(JobServiceError):
        update_job(accounts["hr_id"], job.id, work_type="other")


def test_candidate_cannot_update_job(accounts):
    job = _new_job(accounts["hr_id"])
    with pytest.raises(JobServiceError):
        update_job(accounts["candidate_id"], job.id, title="Forbidden")


def test_search_filters_only_open_jobs(accounts):
    hr_id = accounts["hr_id"]
    python_job = _new_job(hr_id, title="Python Developer")
    java_job = _new_job(hr_id, title="Java Developer")
    _new_job(hr_id, title="Python Stajyer")  # taslak, gorunmemeli
    publish_job(hr_id, python_job.id)
    publish_job(hr_id, java_job.id)
    assert [job.id for job in list_open_jobs("python")] == [python_job.id]
    assert len(list_open_jobs("Developer")) == 2


def test_search_treats_percent_and_underscore_as_plain_text(accounts):
    hr_id = accounts["hr_id"]
    percent = _new_job(hr_id, title="100% Remote")
    underline = _new_job(hr_id, title="Python_Developer")
    ordinary = _new_job(hr_id, title="Python Developer")
    for job in (percent, underline, ordinary):
        publish_job(hr_id, job.id)
    assert [item.id for item in list_open_jobs("%")] == [percent.id]
    assert [item.id for item in list_open_jobs("_")] == [underline.id]


def test_search_rejects_non_text(accounts):
    with pytest.raises(JobServiceError):
        list_open_jobs(42)


def test_hr_can_see_all_job_statuses(accounts):
    hr_id = accounts["hr_id"]
    draft = _new_job(hr_id, title="Taslak")
    opened = _new_job(hr_id, title="Acik")
    closed = _new_job(hr_id, title="Kapali")
    publish_job(hr_id, opened.id)
    publish_job(hr_id, closed.id)
    close_job(hr_id, closed.id)
    assert {job.id for job in list_hr_jobs(hr_id)} == {
        draft.id, opened.id, closed.id
    }
    assert [job.id for job in list_hr_jobs(hr_id, status="open")] == [opened.id]
    assert [job.id for job in list_hr_jobs(hr_id, status="closed")] == [closed.id]


def test_hr_filter_rejects_unknown_status(accounts):
    with pytest.raises(JobServiceError):
        list_hr_jobs(accounts["hr_id"], status="deleted")


def test_candidate_cannot_list_hr_jobs(accounts):
    with pytest.raises(JobServiceError):
        list_hr_jobs(accounts["candidate_id"])


def test_hr_gets_draft_job_details(accounts):
    job = _new_job(accounts["hr_id"])
    assert get_hr_job(accounts["hr_id"], job.id).id == job.id


def test_candidate_cannot_read_hr_job_details(accounts):
    job = _new_job(accounts["hr_id"])
    with pytest.raises(JobServiceError):
        get_hr_job(accounts["candidate_id"], job.id)


def test_candidate_cannot_read_job_history(accounts):
    job = _new_job(accounts["hr_id"])
    with pytest.raises(JobServiceError):
        list_job_status_history(accounts["candidate_id"], job.id)


def test_delete_unpublished_draft_removes_history(accounts):
    job = _new_job(accounts["hr_id"])
    job_id = job.id
    delete_draft_job(accounts["hr_id"], job_id)
    assert db.session.get(JobPosting, job_id) is None
    assert db.session.query(JobStatusHistory).filter_by(job_posting_id=job_id).count() == 0


def test_cannot_delete_published_job(accounts):
    job = _new_job(accounts["hr_id"])
    publish_job(accounts["hr_id"], job.id)
    with pytest.raises(JobServiceError):
        delete_draft_job(accounts["hr_id"], job.id)
    assert db.session.get(JobPosting, job.id) is not None


def test_cannot_delete_draft_with_application(accounts):
    job = _new_job(accounts["hr_id"])
    application = Application(
        candidate_id=accounts["candidate_id"],
        job_posting_id=job.id,
        cv_path="uploads/test.pdf",
        cv_original_name="test.pdf",
        status="received",
    )
    db.session.add(application)
    db.session.commit()
    with pytest.raises(JobServiceError):
        delete_draft_job(accounts["hr_id"], job.id)
    assert db.session.get(JobPosting, job.id) is not None


def test_candidate_cannot_delete_draft(accounts):
    job = _new_job(accounts["hr_id"])
    with pytest.raises(JobServiceError):
        delete_draft_job(accounts["candidate_id"], job.id)


@pytest.mark.parametrize("job_id", ["1", True, 99999])
def test_invalid_or_missing_job_id_is_rejected(accounts, job_id):
    with pytest.raises(JobServiceError):
        get_public_job(job_id)

@pytest.mark.parametrize("status", ["draft", "open", "closed"])
def test_duplicate_job_rejected_in_all_statuses(accounts, status):
    hr = accounts["hr_id"]
    job = _new_job(hr)
    if status != "draft":
        publish_job(hr, job.id)
    if status == "closed":
        close_job(hr, job.id)
    with pytest.raises(JobServiceError, match="zaten mevcut"):
        _new_job(hr)
    assert db.session.query(JobPosting).count() == 1


@pytest.mark.parametrize("title", ["YAZILIM GELISTIRICI", "  Yazilim   Gelistirici  "])
def test_duplicate_job_normalized_identity(accounts, title):
    hr = accounts["hr_id"]
    _new_job(hr)
    with pytest.raises(JobServiceError, match="zaten mevcut"):
        _new_job(hr, title=title)
    assert db.session.query(JobPosting).count() == 1


def test_duplicate_job_rejected_across_hr_accounts(accounts):
    _new_job(accounts["hr_id"])
    other = User(first_name="Other", last_name="HR", email="other@tests.example",
                 password_hash="test_hash", role="hr")
    db.session.add(other)
    db.session.commit()
    with pytest.raises(JobServiceError, match="zaten mevcut"):
        _new_job(other.id)
    assert db.session.query(JobPosting).count() == 1


@pytest.mark.parametrize("overrides", [
    {"work_type": "remote"}, {"department": "Ar-Ge"}, {"location": "Ankara"},
])
def test_distinct_job_identity_allowed(accounts, overrides):
    hr = accounts["hr_id"]
    first = _new_job(hr)
    second = _new_job(hr, **overrides)
    assert first.id != second.id
    assert db.session.query(JobPosting).count() == 2


def test_update_cannot_duplicate_another_job(accounts):
    hr = accounts["hr_id"]
    _new_job(hr)
    second = _new_job(hr, title="Backend Developer")
    with pytest.raises(JobServiceError, match="zaten mevcut"):
        update_job(hr, second.id, title="Yazilim Gelistirici")
    db.session.expire_all()
    assert second.title == "Backend Developer"
    assert list_job_edit_history(hr, second.id) == []


def test_edit_history_records_changed_fields_and_actor(accounts):
    hr = accounts["hr_id"]
    job = _new_job(hr)
    assert list_job_edit_history(hr, job.id) == []
    update_job(hr, job.id, title="Backend Developer", location="Ankara")
    history = list_job_edit_history(hr, job.id)
    assert len(history) == 1
    assert history[0].job_posting_id == job.id
    assert history[0].changed_by == hr
    assert history[0].changed_at is not None
    assert json.loads(history[0].changes_json) == {
        "title": {"before": "Yazilim Gelistirici", "after": "Backend Developer"},
        "location": {"before": "Istanbul", "after": "Ankara"},
    }
    assert len(list_job_status_history(hr, job.id)) == 1


def test_no_op_update_does_not_create_edit_history(accounts):
    hr = accounts["hr_id"]
    job = _new_job(hr)
    update_job(hr, job.id)
    update_job(hr, job.id, title="  Yazilim Gelistirici  ")
    assert list_job_edit_history(hr, job.id) == []


def test_edit_history_is_chronological(accounts):
    hr = accounts["hr_id"]
    job = _new_job(hr)
    update_job(hr, job.id, location="Ankara")
    update_job(hr, job.id, location="Izmir")
    history = list_job_edit_history(hr, job.id)
    assert len(history) == 2
    assert [json.loads(h.changes_json)["location"]["after"] for h in history] == ["Ankara", "Izmir"]
    assert history[0].changed_at <= history[1].changed_at


def test_candidate_cannot_read_edit_history(accounts):
    job = _new_job(accounts["hr_id"])
    with pytest.raises(JobServiceError):
        list_job_edit_history(accounts["candidate_id"], job.id)


def test_delete_draft_removes_edit_history(accounts):
    hr = accounts["hr_id"]
    job = _new_job(hr)
    job_id = job.id
    update_job(hr, job_id, location="Ankara")
    assert len(list_job_edit_history(hr, job_id)) == 1
    delete_draft_job(hr, job_id)
    assert db.session.get(JobPosting, job_id) is None
    assert db.session.query(JobEditHistory).filter_by(job_posting_id=job_id).count() == 0
    assert db.session.query(JobStatusHistory).filter_by(job_posting_id=job_id).count() == 0

def test_other_hr_edit_history_actor(accounts):
    hr = accounts['hr_id']
    job = _new_job(hr)
    other = User(first_name='Other', last_name='HR',
                 email='other@tests.example', password_hash='test_hash', role='hr')
    db.session.add(other)
    db.session.commit()
    update_job(other.id, job.id, location='Ankara')
    history = list_job_edit_history(hr, job.id)
    assert len(history) == 1
    assert history[0].changed_by == other.id
    assert job.created_by == hr
    assert json.loads(history[0].changes_json)['location']['after'] == 'Ankara'


def test_closed_job_cannot_be_deleted(accounts):
    hr = accounts['hr_id']
    job = _new_job(hr)
    publish_job(hr, job.id)
    close_job(hr, job.id)
    with pytest.raises(JobServiceError):
        delete_draft_job(hr, job.id)
    assert db.session.get(JobPosting, job.id).status == 'closed'
    assert len(list_job_status_history(hr, job.id)) == 3


def test_reopened_job_visible_to_candidate(accounts):
    hr = accounts['hr_id']
    job = _new_job(hr)
    publish_job(hr, job.id)
    close_job(hr, job.id)
    assert list_open_jobs() == []
    reopen_job(hr, job.id)
    assert get_public_job(job.id).id == job.id
    assert [item.id for item in list_open_jobs()] == [job.id]


def test_search_matches_title_only(accounts):
    hr = accounts['hr_id']
    matching = _new_job(hr, title='Python Developer')
    other = _new_job(hr, title='Backend Developer', department='Python',
                     location='Python', short_description='Python',
                     description='Python', requirements='Python')
    for job in (matching, other):
        publish_job(hr, job.id)
    assert [item.id for item in list_open_jobs('Python')] == [matching.id]


@pytest.mark.parametrize('field,length', [
    ('title', 150), ('department', 100), ('location', 150),
    ('short_description', 300),
])
def test_maximum_field_length_accepted(accounts, field, length):
    value = 'a' * length
    job = _new_job(accounts['hr_id'], **{field: value})
    assert getattr(job, field) == value


def test_close_preserves_applications(accounts):
    hr = accounts['hr_id']
    job = _new_job(hr)
    publish_job(hr, job.id)
    application = Application(candidate_id=accounts['candidate_id'],
                              job_posting_id=job.id, cv_path='test/cv.pdf',
                              cv_original_name='cv.pdf', status='received')
    db.session.add(application)
    db.session.commit()
    application_id = application.id
    close_job(hr, job.id)
    db.session.expire_all()
    saved = db.session.get(Application, application_id)
    assert saved is not None
    assert saved.status == 'received'
    assert saved.job_posting_id == job.id


def test_other_hr_status_history_actor(accounts):
    hr = accounts['hr_id']
    job = _new_job(hr)
    other = User(first_name='Other', last_name='HR',
                 email='other@tests.example', password_hash='test_hash', role='hr')
    db.session.add(other)
    db.session.commit()
    publish_job(other.id, job.id)
    close_job(hr, job.id)
    history = list_job_status_history(other.id, job.id)
    assert [(h.new_status, h.changed_by) for h in history] == [
        ('draft', hr), ('open', other.id), ('closed', hr),
    ]