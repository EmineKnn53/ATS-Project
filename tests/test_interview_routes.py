"""ESE ATS mulakat HTTP rota ve guvenlik testleri."""
from datetime import datetime

import pytest
from itsdangerous import URLSafeTimedSerializer

from app import create_app
from extensions import db
from models import Application, ApplicationStatusHistory, Interview, User
from services.application_service import (
    create_application, update_hr_application_status,
)
from services.job_service import create_job, publish_job


@pytest.fixture
def data(monkeypatch):
    app = create_app({
        'TESTING': True, 'SECRET_KEY': 'interview-test-only',
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'WTF_CSRF_ENABLED': True,
    })
    clock = [datetime(2030, 1, 1, 9)]
    monkeypatch.setattr('services.interview_service._utc_now', lambda: clock[0])
    with app.app_context():
        assert db.engine.url.database == ':memory:'
        db.create_all()
        try:
            users = [User(first_name=name, last_name='Test',
                          email=f'{key}@interview.example',
                          password_hash='test_hash', role=role)
                     for key, name, role in [('hr', 'Esra', 'hr'),
                         ('hr2', 'Sinem', 'hr'), ('one', 'AdayBir', 'candidate'),
                         ('two', 'AdayIki', 'candidate')]]
            db.session.add_all(users)
            db.session.commit()
            hr, hr2, one, two = [u.id for u in users]
            job = create_job(hr, title='Python Developer', department='IT',
                             location='Istanbul', work_type='hybrid',
                             short_description='Test', description='Test description',
                             requirements='Python SQL')
            publish_job(hr, job.id)
            a = create_application(one, job.id, cv_path='one/cv.pdf',
                                   cv_original_name='cv.pdf')
            b = create_application(two, job.id, cv_path='two/cv.pdf',
                                   cv_original_name='cv.pdf')
            update_hr_application_status(hr, a.id, 'under_review')
            update_hr_application_status(hr, b.id, 'under_review')
            yield dict(client=app.test_client(), hr=hr, hr2=hr2, one=one,
                       two=two, a=a.id, b=b.id, clock=clock)
        finally:
            db.session.remove()
            db.drop_all()


def login(data, who='hr'):
    client = data['client']
    with client.session_transaction() as session:
        session.clear()
        session['user_id'] = data[who]
        session['role'] = 'hr' if who in ('hr', 'hr2') else 'candidate'
        session['csrf_token'] = 'interview-session-token'
    token = URLSafeTimedSerializer(
        'interview-test-only', salt='wtf-csrf-token'
    ).dumps('interview-session-token')
    return client, token


def post(client, url, token, **fields):
    return client.post(url, data={'csrf_token': token, **fields})


def schedule_path(data, key='a'):
    return f"/hr/applications/{data[key]}/interview"


def schedule(data, key='a', date='2030-01-02T14:30'):
    client, token = login(data)
    response = post(client, schedule_path(data, key), token, scheduled_at=date)
    assert response.status_code == 303
    return Interview.query.filter_by(application_id=data[key]).one().id


def interview_path(i, suffix=''):
    return f'/hr/interviews/{i}{suffix}'


def record(i):
    db.session.expire_all()
    return db.session.get(Interview, i)


def application(data, key='a'):
    db.session.expire_all()
    return db.session.get(Application, data[key])


def history(data):
    return ApplicationStatusHistory.query.filter_by(application_id=data['a']).count()


def test_schedule_success(data):
    i = schedule(data)
    assert record(i).scheduled_at == datetime(2030, 1, 2, 11, 30)
    assert record(i).created_by == data['hr']
    assert application(data).status == 'interview'
    assert history(data) == 3


@pytest.mark.parametrize('date', ['', 'invalid', '2030-01-01T11:59', '2030-01-01T12:00'])
def test_invalid_schedule(data, date):
    c, t = login(data)
    r = post(c, schedule_path(data), t, scheduled_at=date)
    assert r.status_code == 303
    assert Interview.query.count() == 0
    assert application(data).status == 'under_review'
    assert history(data) == 2


def test_duplicate_schedule(data):
    schedule(data)
    c, t = login(data)
    assert post(c, schedule_path(data), t, scheduled_at='2030-01-03T14:30').status_code == 303
    assert Interview.query.count() == 1
    assert history(data) == 3


def test_slot_collision(data):
    schedule(data)
    c, t = login(data)
    assert post(c, schedule_path(data, 'b'), t, scheduled_at='2030-01-02T14:30').status_code == 303
    assert Interview.query.count() == 1
    assert application(data, 'b').status == 'under_review'


def test_reschedule(data):
    i = schedule(data)
    c, t = login(data, 'hr2')
    assert post(c, interview_path(i, '/reschedule'), t, scheduled_at='2030-01-03T15:45').status_code == 303
    assert record(i).scheduled_at == datetime(2030, 1, 3, 12, 45)
    assert record(i).created_by == data['hr']
    assert history(data) == 3


def test_reschedule_collision(data):
    i = schedule(data)
    schedule(data, 'b', '2030-01-03T15:45')
    c, t = login(data)
    assert post(c, interview_path(i, '/reschedule'), t, scheduled_at='2030-01-03T15:45').status_code == 303
    assert record(i).scheduled_at == datetime(2030, 1, 2, 11, 30)


def test_early_completion(data):
    i = schedule(data)
    c, t = login(data)
    assert post(c, interview_path(i, '/complete'), t, result='positive').status_code == 303
    assert record(i).status == 'scheduled'
    assert record(i).result is None
    assert application(data).status == 'interview'
    assert history(data) == 3


@pytest.mark.parametrize('result,status', [('positive','accepted'), ('negative','rejected')])
def test_complete_and_candidate_feedback(data, result, status):
    i = schedule(data)
    data['clock'][0] = datetime(2030, 1, 2, 11, 30)
    c, t = login(data, 'hr2')
    r = post(c, interview_path(i, '/complete'), t, result=result, evaluation_note=' Unique evaluation note ')
    assert r.status_code == 303
    assert record(i).status == 'completed'
    assert record(i).result == result
    assert record(i).evaluation_note == 'Unique evaluation note'
    assert application(data).status == status
    assert history(data) == 4
    row = ApplicationStatusHistory.query.filter_by(application_id=data['a'], new_status=status).one()
    assert row.changed_by == data['hr2']
    html = c.get(interview_path(i)).get_data(as_text=True)
    assert 'Esra Test' in html and 'Sinem Test' in html
    c, _ = login(data, 'one')
    r = c.get(f"/applications/{data['a']}")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    assert 'Unique evaluation note' in html
    assert 'Esra Test' not in html and 'Sinem Test' not in html
    c, _ = login(data, 'two')
    assert c.get(f"/applications/{data['a']}").status_code == 404


@pytest.mark.parametrize('result', ['', 'invalid'])
def test_invalid_result(data, result):
    i = schedule(data)
    data['clock'][0] = datetime(2030, 1, 2, 12)
    c, t = login(data)
    assert post(c, interview_path(i, '/complete'), t, result=result).status_code == 303
    assert record(i).status == 'scheduled'
    assert history(data) == 3


def test_completed_immutable(data):
    i = schedule(data)
    data['clock'][0] = datetime(2030, 1, 2, 12)
    c, t = login(data)
    post(c, interview_path(i, '/complete'), t, result='positive')
    assert record(i).evaluation_note is None
    post(c, interview_path(i, '/complete'), t, result='negative')
    post(c, interview_path(i, '/reschedule'), t, scheduled_at='2030-01-04T14:30')
    assert record(i).result == 'positive'
    assert record(i).scheduled_at == datetime(2030, 1, 2, 11, 30)
    assert history(data) == 4


@pytest.mark.parametrize('query', ['', '?status=scheduled', '?status=completed'])
def test_list(data, query):
    schedule(data)
    c, _ = login(data)
    r = c.get('/hr/interviews' + query)
    assert r.status_code == 200
    assert r.headers['Cache-Control'] == 'private, no-store'
    assert ('AdayBir Test' in r.get_data(as_text=True)) == (query != '?status=completed')


def test_invalid_filter(data):
    c, _ = login(data)
    assert c.get('/hr/interviews?status=invalid').status_code == 400


def test_detail(data):
    i = schedule(data)
    c, _ = login(data, 'hr2')
    r = c.get(interview_path(i))
    assert r.status_code == 200
    assert r.headers['Cache-Control'] == 'private, no-store'
    assert 'Esra Test' in r.get_data(as_text=True)


@pytest.mark.parametrize('target', ['list', 'detail', 'schedule', 'reschedule', 'complete'])
@pytest.mark.parametrize('who', ['anonymous', 'one'])
def test_unauthorized(data, target, who):
    i = schedule(data)
    c, t = login(data, 'one')
    if who == 'anonymous':
        with c.session_transaction() as s:
            s.clear()
    urls = {'list': '/hr/interviews', 'detail': interview_path(i),
            'schedule': schedule_path(data, 'b'),
            'reschedule': interview_path(i, '/reschedule'),
            'complete': interview_path(i, '/complete')}
    r = c.open(urls[target], method='GET' if target in ('list','detail') else 'POST', data={'csrf_token': t})
    assert r.status_code == (302 if who == 'anonymous' else 403)
    assert record(i).status == 'scheduled'
    assert Interview.query.count() == 1


@pytest.mark.parametrize('target', ['schedule', 'reschedule', 'complete'])
@pytest.mark.parametrize('token', [None, 'invalid'])
def test_csrf(data, target, token):
    i = schedule(data)
    c, _ = login(data)
    urls = {'schedule': schedule_path(data, 'b'), 'reschedule': interview_path(i, '/reschedule'), 'complete': interview_path(i, '/complete')}
    fields = {'scheduled_at': '2030-01-04T14:30', 'result': 'positive'}
    if token is not None:
        fields['csrf_token'] = token
    assert c.post(urls[target], data=fields).status_code == 400
    assert record(i).status == 'scheduled'
    assert Interview.query.count() == 1


@pytest.mark.parametrize('suffix', ['', '/reschedule', '/complete'])
def test_missing_interview(data, suffix):
    c, t = login(data)
    assert c.open(interview_path(999999, suffix), method='POST' if suffix else 'GET', data={'csrf_token': t}).status_code == 404


def test_missing_application(data):
    c, t = login(data)
    assert post(c, '/hr/applications/999999/interview', t).status_code == 404


@pytest.mark.parametrize('target', ['schedule', 'reschedule', 'complete'])
def test_get_mutation_not_allowed(data, target):
    i = schedule(data)
    c, _ = login(data)
    urls = {'schedule': schedule_path(data), 'reschedule': interview_path(i, '/reschedule'), 'complete': interview_path(i, '/complete')}
    assert c.get(urls[target]).status_code == 405