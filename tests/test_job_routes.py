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