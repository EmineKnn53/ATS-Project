"""ESE ATS IK basvuru HTTP rota ve guvenlik testleri."""
from datetime import datetime
from unittest.mock import Mock

import pytest
from itsdangerous import URLSafeTimedSerializer
from app import create_app
from extensions import db
from models import User, Application, ApplicationStatusHistory
from services.job_service import create_job, publish_job, close_job
from services.application_service import create_application
from services.cv_service import CVServiceError

PDF = b'%PDF-1.4\nTest PDF\n%%EOF'


@pytest.fixture
def data(monkeypatch):
    app = create_app({'TESTING': True, 'SECRET_KEY': 'route-test-only',
                      'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
                      'WTF_CSRF_ENABLED': True})
    download = Mock(return_value=PDF)
    monkeypatch.setattr('app.download_cv', download)
    with app.app_context():
        assert db.engine.url.database == ':memory:'
        db.create_all()
        try:
            users = [User(first_name=name, last_name='Test',
                          email=f'{key}@hr-routes.example',
                          password_hash='test_hash', role=role)
                     for key, name, role in [('hr', 'Emine', 'hr'),
                         ('hr2', 'Esra', 'hr'), ('one', 'Fatma', 'candidate'),
                         ('two', 'Zeynep', 'candidate')]]
            db.session.add_all(users)
            db.session.commit()
            hr, hr2, one, two = [u.id for u in users]
            jobs = []
            for title in ['Python Developer', 'Java Developer', 'Empty Developer']:
                job = create_job(hr, title=title, department='IT',
                                 location='Istanbul', work_type='hybrid',
                                 short_description='Test', description='Test description',
                                 requirements='Python SQL')
                jobs.append(job.id)
                publish_job(hr, job.id)
            a = create_application(one, jobs[0], cv_path=f'{one}/old.pdf',
                                   cv_original_name='old.pdf', cover_letter='Original letter')
            b = create_application(two, jobs[1], cv_path=f'{two}/other.pdf',
                                   cv_original_name='other.pdf')
            a.applied_at = datetime(2025, 1, 1)
            b.applied_at = datetime(2025, 1, 2)
            b.status = 'under_review'
            db.session.commit()
            yield dict(app=app, client=app.test_client(), hr=hr, hr2=hr2,
                       one=one, two=two, jobs=jobs, a=a.id, b=b.id,
                       download=download)
        finally:
            db.session.remove()
            db.drop_all()


def login(data, who='hr'):
    client = data['client']
    with client.session_transaction() as s:
        s.clear()
        s['user_id'] = data[who]
        s['role'] = 'hr' if who in ('hr', 'hr2') else 'candidate'
        s['csrf_token'] = 'test-session-csrf'
    token = URLSafeTimedSerializer('route-test-only', salt='wtf-csrf-token').dumps('test-session-csrf')
    return client, token


def path(data, suffix=''):
    return f"/hr/applications/{data['a']}{suffix}"


def record(data):
    db.session.expire_all()
    return db.session.get(Application, data['a'])


def history(data):
    return ApplicationStatusHistory.query.filter_by(application_id=data['a']).all()


def post_status(data, status, who='hr'):
    c, token = login(data, who)
    return c.post(path(data, '/status'), data={'csrf_token': token, 'new_status': status})


@pytest.mark.parametrize('who', ['hr', 'hr2'])
def test_general_list(data, who):
    c, _ = login(data, who)
    r = c.get('/hr/applications')
    assert r.status_code == 200
    assert 'Python Developer' in r.get_data(as_text=True)
    assert 'Java Developer' in r.get_data(as_text=True)
    assert r.headers['Cache-Control'] == 'private, no-store'


@pytest.mark.parametrize('sort,first,second', [('newest', 'Java Developer', 'Python Developer'), ('oldest', 'Python Developer', 'Java Developer')])
def test_sort(data, sort, first, second):
    c, _ = login(data)
    r = c.get('/hr/applications', query_string={'sort': sort})
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert body.index(first) < body.index(second)


@pytest.mark.parametrize('status,visible,hidden', [('received', 'Python Developer', 'Java Developer'), ('under_review', 'Java Developer', 'Python Developer')])
def test_filter(data, status, visible, hidden):
    c, _ = login(data)
    r = c.get('/hr/applications', query_string={'status': status})
    assert r.status_code == 200
    assert visible in r.get_data(as_text=True)
    assert hidden not in r.get_data(as_text=True)


def test_job_specific_list(data):
    c, _ = login(data)
    r = c.get(f"/hr/jobs/{data['jobs'][0]}/applications")
    assert r.status_code == 200
    assert 'Python Developer' in r.get_data(as_text=True)
    assert 'Java Developer' not in r.get_data(as_text=True)
    assert r.headers['Cache-Control'] == 'private, no-store'


def test_empty_job_list(data):
    c, _ = login(data)
    r = c.get(f"/hr/jobs/{data['jobs'][2]}/applications")
    assert r.status_code == 200
    assert 'Fatma Test' not in r.get_data(as_text=True)
    assert 'Zeynep Test' not in r.get_data(as_text=True)


@pytest.mark.parametrize('query', [{'status': 'invalid'}, {'sort': 'invalid'}, {'sort': ''}])
@pytest.mark.parametrize('specific', [False, True])
def test_invalid_filters(data, query, specific):
    c, _ = login(data)
    url = f"/hr/jobs/{data['jobs'][0]}/applications" if specific else '/hr/applications'
    assert c.get(url, query_string=query).status_code == 400


@pytest.mark.parametrize('who', ['hr', 'hr2'])
def test_detail(data, who):
    c, _ = login(data, who)
    r = c.get(path(data))
    assert r.status_code == 200
    for value in ('Fatma Test', 'Python Developer', 'Original letter'):
        assert value in r.get_data(as_text=True)
    assert r.headers['Cache-Control'] == 'private, no-store'


def test_cv(data):
    c, _ = login(data)
    r = c.get(path(data, '/cv'))
    assert r.status_code == 200 and r.data == PDF
    assert r.mimetype == 'application/pdf'
    assert 'inline' in r.headers['Content-Disposition']
    assert 'old.pdf' in r.headers['Content-Disposition']
    for key, value in {'Cache-Control': 'private, no-store', 'Pragma': 'no-cache', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer'}.items():
        assert r.headers[key] == value
    data['download'].assert_called_once_with(f"{data['one']}/old.pdf")


def test_cv_failure(data):
    c, _ = login(data)
    data['download'].side_effect = CVServiceError('Test error')
    assert c.get(path(data, '/cv')).status_code == 502


@pytest.mark.parametrize('url', ['/hr/applications/999999', '/hr/applications/999999/cv', '/hr/jobs/999999/applications'])
def test_missing_get(data, url):
    c, _ = login(data)
    assert c.get(url).status_code == 404
    data['download'].assert_not_called()


def test_missing_status_post(data):
    c, t = login(data)
    assert c.post('/hr/applications/999999/status', data={'csrf_token': t, 'new_status': 'under_review'}).status_code == 404


@pytest.mark.parametrize('target', ['list', 'job', 'detail', 'cv', 'status'])
@pytest.mark.parametrize('who', ['anonymous', 'one'])
def test_access_denied(data, target, who):
    urls = {'list': '/hr/applications', 'job': f"/hr/jobs/{data['jobs'][0]}/applications", 'detail': path(data), 'cv': path(data, '/cv'), 'status': path(data, '/status')}
    c = data['client'] if who == 'anonymous' else login(data, who)[0]
    r = c.post(urls[target], data={'new_status': 'under_review'}) if target == 'status' else c.get(urls[target])
    assert r.status_code == (302 if who == 'anonymous' else 403)
    if who == 'anonymous':
        assert r.headers['Location'].endswith('/login')
    assert record(data).status == 'received' and len(history(data)) == 1
    data['download'].assert_not_called()


@pytest.mark.parametrize('token', [None, 'invalid'])
def test_csrf(data, token):
    c, _ = login(data)
    fields = {'new_status': 'under_review'}
    if token is not None:
        fields['csrf_token'] = token
    assert c.post(path(data, '/status'), data=fields).status_code == 400
    assert record(data).status == 'received' and len(history(data)) == 1


def test_status_get_not_allowed(data):
    c, _ = login(data)
    assert c.get(path(data, '/status')).status_code == 405


def test_status_transitions_and_actors(data):
    r = post_status(data, 'under_review')
    assert r.status_code == 303 and r.headers['Location'].endswith(path(data))
    assert record(data).status == 'under_review'
    r = post_status(data, 'rejected', 'hr2')
    assert r.status_code == 303
    assert record(data).status == 'rejected'
    assert {(h.old_status, h.new_status, h.changed_by) for h in history(data)} == {
        (None, 'received', data['one']), ('received', 'under_review', data['hr']),
        ('under_review', 'rejected', data['hr2'])}
    c, _ = login(data)
    body = c.get(path(data)).get_data(as_text=True)
    assert 'Emine Test' in body and 'Esra Test' in body


@pytest.mark.parametrize('status', ['', 'invalid', 'received', 'interview', 'accepted', 'rejected', 'withdrawn'])
def test_forbidden_transition(data, status):
    assert post_status(data, status).status_code == 303
    assert record(data).status == 'received' and len(history(data)) == 1


@pytest.mark.parametrize('status', ['interview', 'accepted', 'rejected', 'withdrawn'])
def test_terminal_or_interview_status(data, status):
    record(data).status = status
    db.session.commit()
    assert post_status(data, 'under_review').status_code == 303
    assert record(data).status == status and len(history(data)) == 1


# Hafta 7: ek filtre ve kapali ilan senaryolari.
@pytest.mark.parametrize('status', ['interview', 'accepted', 'rejected', 'withdrawn'])
def test_additional_status_filters(data, status):
    record(data).status = status
    db.session.commit()
    c, _ = login(data)
    r = c.get('/hr/applications', query_string={'status': status})
    assert r.status_code == 200
    body = r.get_data(as_text=True)
    assert 'Python Developer' in body
    assert 'Java Developer' not in body


def test_job_specific_status_filter(data):
    c, _ = login(data)
    url = f"/hr/jobs/{data['jobs'][0]}/applications"
    r = c.get(url, query_string={'status': 'received'})
    assert r.status_code == 200
    assert 'Fatma Test' in r.get_data(as_text=True)
    r = c.get(url, query_string={'status': 'under_review'})
    assert r.status_code == 200
    assert 'Fatma Test' not in r.get_data(as_text=True)
    assert 'Zeynep Test' not in r.get_data(as_text=True)


def test_closed_job_applications_remain_visible(data):
    close_job(data['hr'], data['jobs'][0])
    c, _ = login(data, 'hr2')
    for url in ('/hr/applications', f"/hr/jobs/{data['jobs'][0]}/applications", path(data)):
        r = c.get(url)
        assert r.status_code == 200
        assert 'Fatma Test' in r.get_data(as_text=True)
    assert record(data).status == 'received'


def test_closed_job_application_status_can_change(data):
    close_job(data['hr'], data['jobs'][0])
    r = post_status(data, 'under_review', 'hr2')
    assert r.status_code == 303
    assert record(data).status == 'under_review'
    assert len(history(data)) == 2
    assert any(h.old_status == 'received' and h.new_status == 'under_review'
               and h.changed_by == data['hr2'] for h in history(data))