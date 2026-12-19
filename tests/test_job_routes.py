"""ESE ATS iş ilanı HTTP rota ve yetkilendirme testleri."""

import pytest

from app import create_app
from extensions import db
from models import User
from services.job_service import (
    create_job,
    publish_job,
    close_job,
    reopen_job,
)


@pytest.fixture
def test_data():
    """Her test için bağımsız SQLite veritabanı oluşturur."""

    app = create_app(
        {
            "TESTING": True,
            "WTF_CSRF_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": "sqlite:///:memory:",
        }
    )

    with app.app_context():
        db.create_all()

        hr = User(
            first_name="Test",
            last_name="Yetkili",
            email="ik@routes.example",
            password_hash="test_hash",
            role="hr",
        )

        candidate = User(
            first_name="Test",
            last_name="Aday",
            email="aday@routes.example",
            password_hash="test_hash",
            role="candidate",
        )

        db.session.add_all([hr, candidate])
        db.session.commit()

        def new_job(title):
            return create_job(
                hr.id,
                title=title,
                department="Bilgi Teknolojileri",
                location="Istanbul",
                work_type="hybrid",
                short_description="Test kisa aciklama",
                description="Web uygulamalari gelistirme",
                requirements="Python ve SQL bilgisi",
            )

        open_job = new_job("Python Developer")
        second_job = new_job("Java Developer")
        draft_job = new_job("Python Taslak Ilan")
        closed_job = new_job("Python Kapali Ilan")

        publish_job(hr.id, open_job.id)
        publish_job(hr.id, second_job.id)
        publish_job(hr.id, closed_job.id)
        close_job(hr.id, closed_job.id)

        try:
            yield {
                "client": app.test_client(),
                "hr_id": hr.id,
                "candidate_id": candidate.id,
                "open_id": open_job.id,
                "second_id": second_job.id,
                "draft_id": draft_job.id,
                "closed_id": closed_job.id,
            }

        finally:
            db.session.remove()
            db.drop_all()


def login_as(data, role):
    """Test istemcisinde belirtilen role ait oturum oluşturur."""

    client = data["client"]

    with client.session_transaction() as session:
        session.clear()
        session["user_id"] = data[f"{role}_id"]
        session["role"] = role

    return client


# ============================================================
# ADAY İLAN LİSTELEME TESTLERİ
# ============================================================


def test_candidate_jobs_page_opens(test_data):
    client = login_as(test_data, "candidate")

    response = client.get("/jobs")

    assert response.status_code == 200
    assert "İş İlanları" in response.get_data(as_text=True)


def test_candidate_sees_only_open_jobs(test_data):
    client = login_as(test_data, "candidate")

    response = client.get("/jobs")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Python Developer" in html
    assert "Java Developer" in html
    assert "Python Taslak Ilan" not in html
    assert "Python Kapali Ilan" not in html


def test_candidate_name_is_displayed(test_data):
    client = login_as(test_data, "candidate")

    response = client.get("/jobs")

    assert response.status_code == 200
    assert "Test Aday" in response.get_data(as_text=True)


def test_empty_job_list_message(test_data):
    client = login_as(test_data, "candidate")

    close_job(test_data["hr_id"], test_data["open_id"])
    close_job(test_data["hr_id"], test_data["second_id"])

    response = client.get("/jobs")

    assert response.status_code == 200
    assert (
        "Henüz açık iş ilanı bulunmuyor."
        in response.get_data(as_text=True)
    )


# ============================================================
# ADAY İLAN ARAMA TESTLERİ
# ============================================================


@pytest.mark.parametrize(
    "search",
    ["Python", "python", "PYTHON"],
)
def test_candidate_search_is_case_insensitive(test_data, search):
    client = login_as(test_data, "candidate")

    response = client.get(
        "/jobs",
        query_string={"search": search},
    )

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Python Developer" in html
    assert "Java Developer" not in html
    assert "Python Taslak Ilan" not in html
    assert "Python Kapali Ilan" not in html


def test_candidate_search_no_results(test_data):
    client = login_as(test_data, "candidate")

    response = client.get(
        "/jobs",
        query_string={"search": "Muhasebe"},
    )

    assert response.status_code == 200
    assert (
        "Aramanıza uygun ilan bulunamadı."
        in response.get_data(as_text=True)
    )


def test_candidate_empty_search_lists_all_open_jobs(test_data):
    client = login_as(test_data, "candidate")

    response = client.get(
        "/jobs",
        query_string={"search": ""},
    )

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Python Developer" in html
    assert "Java Developer" in html


def test_candidate_search_only_checks_position_title(test_data):
    client = login_as(test_data, "candidate")

    response = client.get(
        "/jobs",
        query_string={"search": "Istanbul"},
    )

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Python Developer" not in html
    assert "Java Developer" not in html
    assert "Aramanıza uygun ilan bulunamadı." in html


# ============================================================
# ADAY İLAN DETAY TESTLERİ
# ============================================================


def test_candidate_open_job_detail(test_data):
    client = login_as(test_data, "candidate")

    response = client.get(
        f"/jobs/{test_data['open_id']}"
    )

    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Python Developer" in html
    assert "Bilgi Teknolojileri" in html
    assert "Istanbul" in html
    assert "Hibrit" in html
    assert "Test kisa aciklama" in html
    assert "Web uygulamalari gelistirme" in html
    assert "Python ve SQL bilgisi" in html
    assert "Test Aday" in html


@pytest.mark.parametrize(
    "job_key",
    ["draft_id", "closed_id"],
)
def test_candidate_cannot_access_hidden_job(test_data, job_key):
    client = login_as(test_data, "candidate")

    response = client.get(
        f"/jobs/{test_data[job_key]}"
    )

    assert response.status_code == 404


def test_candidate_missing_job_returns_404(test_data):
    client = login_as(test_data, "candidate")

    response = client.get("/jobs/999999")

    assert response.status_code == 404


def test_reopened_job_becomes_visible(test_data):
    client = login_as(test_data, "candidate")

    reopen_job(
        test_data["hr_id"],
        test_data["closed_id"],
    )

    response = client.get("/jobs")

    assert response.status_code == 200
    assert "Python Kapali Ilan" in response.get_data(as_text=True)

    detail = client.get(
        f"/jobs/{test_data['closed_id']}"
    )

    assert detail.status_code == 200


# ============================================================
# ROL VE OTURUM GÜVENLİĞİ TESTLERİ
# ============================================================


def test_candidate_cannot_access_hr_jobs(test_data):
    client = login_as(test_data, "candidate")

    response = client.get("/hr/jobs")

    assert response.status_code == 403


def test_candidate_cannot_access_hr_job_detail(test_data):
    client = login_as(test_data, "candidate")

    response = client.get(
        f"/hr/jobs/{test_data['open_id']}"
    )

    assert response.status_code == 403


def test_hr_cannot_access_candidate_jobs(test_data):
    client = login_as(test_data, "hr")

    response = client.get("/jobs")

    assert response.status_code == 403


def test_hr_cannot_access_candidate_job_detail(test_data):
    client = login_as(test_data, "hr")

    response = client.get(
        f"/jobs/{test_data['open_id']}"
    )

    assert response.status_code == 403


@pytest.mark.parametrize(
    "path",
    ["/jobs", "/hr/jobs", "/jobs/1", "/hr/jobs/1"],
)
def test_unauthenticated_user_redirected_to_login(test_data, path):
    client = test_data["client"]

    response = client.get(path)

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_invalid_session_user_redirected_to_login(test_data):
    client = test_data["client"]

    with client.session_transaction() as session:
        session["user_id"] = 999999
        session["role"] = "candidate"

    response = client.get("/jobs")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")

    with client.session_transaction() as session:
        assert session.get("user_id") is None


def test_session_role_must_match_database_role(test_data):
    client = test_data["client"]

    with client.session_transaction() as session:
        session["user_id"] = test_data["candidate_id"]
        session["role"] = "hr"

    response = client.get("/hr/jobs")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")

    with client.session_transaction() as session:
        assert session.get("user_id") is None
        assert session.get("role") is None


# ============================================================
# ANA SAYFA YÖNLENDİRME TESTLERİ
# ============================================================


def test_candidate_home_redirects_to_jobs(test_data):
    client = login_as(test_data, "candidate")

    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/jobs")

    final_response = client.get("/", follow_redirects=True)

    assert final_response.status_code == 200
    assert final_response.request.path == "/jobs"


def test_hr_home_redirects_to_hr_dashboard(test_data):
    client = login_as(test_data, "hr")

    response = client.get("/")

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/hr/dashboard")

    final_response = client.get("/", follow_redirects=True)

    assert final_response.status_code == 200
    assert final_response.request.path == "/hr/dashboard"

# 7. hafta: IK ilan yonetimi HTTP testleri.

def _hr_job_fields(**overrides):
    fields = dict(title="Yeni Backend Developer", department="BT",
                  location="Istanbul", work_type="hybrid",
                  short_description="Kisa aciklama", description="Is tanimi",
                  requirements="Python ve SQL")
    fields.update(overrides)
    return fields


def test_hr_new_job_form(test_data):
    assert login_as(test_data, "hr").get("/hr/jobs/new").status_code == 200


def test_hr_creates_draft_via_form(test_data):
    from models import JobPosting, JobStatusHistory
    client = login_as(test_data, "hr")
    response = client.post("/hr/jobs/new", data=_hr_job_fields())
    job = JobPosting.query.filter_by(title="Yeni Backend Developer").one()
    assert response.status_code == 302
    assert response.headers["Location"].endswith(f"/hr/jobs/{job.id}")
    assert job.status == "draft"
    assert JobStatusHistory.query.filter_by(job_posting_id=job.id).one().new_status == "draft"


def test_hr_duplicate_form_rejected(test_data):
    from models import JobPosting
    client = login_as(test_data, "hr")
    fields = _hr_job_fields(title="Python Developer", department="Bilgi Teknolojileri")
    response = client.post("/hr/jobs/new", data=fields)
    assert response.status_code == 200
    assert JobPosting.query.count() == 4


def test_hr_edit_form(test_data):
    client = login_as(test_data, "hr")
    assert client.get(f"/hr/jobs/{test_data['open_id']}/edit").status_code == 200


def test_hr_edits_job_and_history(test_data):
    from models import JobPosting, JobEditHistory
    client = login_as(test_data, "hr")
    job_id = test_data["open_id"]
    response = client.post(f"/hr/jobs/{job_id}/edit", data=_hr_job_fields())
    assert response.status_code == 302
    db.session.expire_all()
    job = db.session.get(JobPosting, job_id)
    assert job.title == "Yeni Backend Developer"
    assert job.status == "open"
    history = JobEditHistory.query.filter_by(job_posting_id=job_id).one()
    assert history.changed_by == test_data["hr_id"]
    html = client.get(f"/hr/jobs/{job_id}").get_data(as_text=True)
    assert "Yeni Backend Developer" in html
    assert "Test Yetkili" in html


@pytest.mark.parametrize("status,visible,hidden", [
    ("draft", "Python Taslak Ilan", "Python Developer"),
    ("open", "Python Developer", "Python Taslak Ilan"),
    ("closed", "Python Kapali Ilan", "Java Developer"),
])
def test_hr_job_status_filter(test_data, status, visible, hidden):
    response = login_as(test_data, "hr").get("/hr/jobs", query_string={"status": status})
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert visible in html and hidden not in html


def test_hr_invalid_job_filter(test_data):
    assert login_as(test_data, "hr").get("/hr/jobs?status=invalid").status_code == 400


@pytest.mark.parametrize("action,key,expected", [
    ("publish", "draft_id", "open"),
    ("close", "open_id", "closed"),
    ("reopen", "closed_id", "open"),
])
def test_hr_job_status_action(test_data, action, key, expected):
    from models import JobPosting, JobStatusHistory
    client = login_as(test_data, "hr")
    job_id = test_data[key]
    response = client.post(f"/hr/jobs/{job_id}/{action}")
    assert response.status_code == 302
    db.session.expire_all()
    assert db.session.get(JobPosting, job_id).status == expected
    row = JobStatusHistory.query.filter_by(job_posting_id=job_id).order_by(JobStatusHistory.id.desc()).first()
    assert row.new_status == expected
    assert row.changed_by == test_data["hr_id"]


def test_hr_deletes_draft(test_data):
    from models import JobPosting, JobStatusHistory
    job_id = test_data["draft_id"]
    response = login_as(test_data, "hr").post(f"/hr/jobs/{job_id}/delete")
    assert response.status_code == 302
    assert db.session.get(JobPosting, job_id) is None
    assert JobStatusHistory.query.filter_by(job_posting_id=job_id).count() == 0


@pytest.mark.parametrize("key", ["open_id", "closed_id"])
def test_hr_cannot_delete_published_job(test_data, key):
    from models import JobPosting
    job_id = test_data[key]
    response = login_as(test_data, "hr").post(f"/hr/jobs/{job_id}/delete")
    assert response.status_code == 302
    assert db.session.get(JobPosting, job_id) is not None


@pytest.mark.parametrize("suffix", ["publish", "close", "reopen", "delete"])
def test_job_mutations_require_post(test_data, suffix):
    client = login_as(test_data, "hr")
    assert client.get(f"/hr/jobs/{test_data['draft_id']}/{suffix}").status_code == 405