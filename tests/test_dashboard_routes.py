"""ESE ATS dashboard HTTP and template context tests."""
from datetime import datetime, timedelta, timezone

import pytest
from flask import template_rendered

from app import create_app
from extensions import db
from models import User
from services import interview_service
from services.application_service import (
    create_application, update_hr_application_status, withdraw_application,
)
from services.job_service import create_job, publish_job

NOW = datetime(2030, 1, 2, 10, tzinfo=timezone.utc)


class FixedDateTime(datetime):
    @classmethod
    def now(cls, tz=None):
        return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)


@pytest.fixture
def data(monkeypatch):
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'WTF_CSRF_ENABLED': False,
    })
    monkeypatch.setattr('app.datetime', FixedDateTime)
    clock = [NOW.replace(tzinfo=None) - timedelta(days=2)]
    monkeypatch.setattr(interview_service, '_utc_now', lambda: clock[0])
    with app.app_context():
        assert db.engine.url.database == ':memory:'
        db.create_all()
        try:
            users = [User(first_name=name, last_name='Test',
                          email=f'{name.lower()}@dashboard.example',
                          password_hash='test_hash', role=role)
                     for name, role in [('Sinem', 'hr'), ('Emine', 'hr'),
                                        ('Esra', 'hr'), ('Candidate', 'candidate')]]
            db.session.add_all(users)
            db.session.commit()
            yield dict(app=app, client=app.test_client(), clock=clock,
                       **{u.first_name: u.id for u in users})
        finally:
            db.session.remove()
            db.drop_all()


def login(data, who='Sinem'):
    client = data['client']
    with client.session_transaction() as session:
        session.clear()
        session['user_id'] = data[who]
        session['role'] = 'candidate' if who == 'Candidate' else 'hr'
    return client


def application(data, title, status='received'):
    hr = data['Sinem']
    job = create_job(hr, title=title, department='BT', location='Istanbul',
                     work_type='hybrid', short_description='Test',
                     description='Web development', requirements='Python SQL')
    publish_job(hr, job.id)
    a = create_application(data['Candidate'], job.id, cv_path='test/cv.pdf',
                           cv_original_name='cv.pdf')
    if status == 'withdrawn':
        withdraw_application(data['Candidate'], a.id)
    elif status != 'received':
        update_hr_application_status(hr, a.id, 'under_review')
        if status == 'rejected':
            update_hr_application_status(hr, a.id, 'rejected')
    return a


def schedule(data, title, offset):
    a = application(data, title, 'under_review')
    return interview_service.schedule_interview(
        data['Sinem'], a.id,
        scheduled_at=NOW.replace(tzinfo=None) + timedelta(minutes=offset),
    )


def dashboard(data, who='Sinem'):
    captured = []

    def record(sender, template, context, **kwargs):
        captured.append((template.name, context))

    with template_rendered.connected_to(record, data['app']):
        response = login(data, who).get('/hr/dashboard')
    assert response.status_code == 200
    assert len(captured) == 1
    assert captured[0][0] == 'hr/dashboard.html'
    return response, captured[0][1]


def test_empty_dashboard(data):
    _, context = dashboard(data)
    assert context['pending'] == {'received': 0, 'under_review': 0, 'upcoming': 0}
    assert context['upcoming_interviews'] == []


def test_pending_counts(data):
    for index, status in enumerate(['received', 'received', 'under_review',
                                    'withdrawn', 'rejected']):
        application(data, f'Position {index}', status)
    schedule(data, 'Future position', 60)
    _, context = dashboard(data)
    assert context['pending'] == {'received': 2, 'under_review': 1, 'upcoming': 1}


def test_upcoming_excludes_past_and_completed(data):
    schedule(data, 'Past position', -60)
    completed = schedule(data, 'Completed position', -30)
    data['clock'][0] = NOW.replace(tzinfo=None)
    interview_service.complete_interview(data['Sinem'], completed.id, result='positive')
    future = schedule(data, 'Future position', 60)
    _, context = dashboard(data)
    assert context['pending']['upcoming'] == 1
    assert [row['id'] for row in context['upcoming_interviews']] == [future.id]


def test_exact_time_included(data):
    i = schedule(data, 'Current position', 0)
    _, context = dashboard(data)
    assert context['pending']['upcoming'] == 1
    assert context['upcoming_interviews'][0]['id'] == i.id


def test_upcoming_limit_order_and_details(data):
    records = {offset: schedule(data, f'Position {offset}', offset)
               for offset in [60, 10, 40, 20, 50, 30]}
    _, context = dashboard(data)
    assert context['pending']['upcoming'] == 6
    rows = context['upcoming_interviews']
    assert [row['id'] for row in rows] == [records[n].id for n in [10, 20, 30, 40, 50]]
    for row, offset in zip(rows, [10, 20, 30, 40, 50]):
        assert row['candidate_name'] == 'Candidate Test'
        assert row['job_title'] == f'Position {offset}'
        assert row['scheduled_at'] == NOW.replace(tzinfo=None) + timedelta(minutes=offset)


@pytest.mark.parametrize('who', ['Sinem', 'Emine', 'Esra'])
def test_hr_team_and_current_user(data, who):
    response, context = dashboard(data, who)
    assert [u.first_name for u in context['hr_team']] == ['Emine', 'Esra', 'Sinem']
    assert all(u.role == 'hr' for u in context['hr_team'])
    assert context['current_hr_id'] == data[who]
    assert context['hr_name'] == f'{who} Test'
    assert context['current_date'] == NOW
    html = response.get_data(as_text=True)
    assert all(f'{name} Test' in html for name in ['Emine', 'Esra', 'Sinem'])


def test_cache_control(data):
    response, _ = dashboard(data)
    assert response.headers['Cache-Control'] == 'private, no-store'


def test_anonymous_redirect(data):
    response = data['client'].get('/hr/dashboard')
    assert response.status_code == 302
    assert response.headers['Location'].endswith('/login')


def test_candidate_forbidden(data):
    assert login(data, 'Candidate').get('/hr/dashboard').status_code == 403


def test_forged_role_rejected(data):
    client = login(data, 'Candidate')
    with client.session_transaction() as session:
        session['role'] = 'hr'
    assert client.get('/hr/dashboard').status_code == 302


def test_post_not_allowed(data):
    assert login(data).post('/hr/dashboard').status_code == 405