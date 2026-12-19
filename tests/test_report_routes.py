"""ESE ATS raporlama HTTP rota ve guvenlik testleri."""
import csv
from io import StringIO
from urllib.parse import urlsplit

import pytest
from flask import template_rendered

from app import create_app
from extensions import db
from models import User
from services.application_service import create_application
from services.job_service import create_job, publish_job, close_job


@pytest.fixture
def data():
    app = create_app({
        'TESTING': True, 'SECRET_KEY': 'report-route-test-only',
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'WTF_CSRF_ENABLED': True,
    })
    with app.app_context():
        assert db.engine.url.database == ':memory:'
        db.create_all()
        try:
            users = [User(first_name=name, last_name='Test',
                          email=f'{name.lower()}@reports.example',
                          password_hash='test_hash', role=role)
                     for name, role in [('Sinem', 'hr'), ('Emine', 'hr'),
                                        ('Aday', 'candidate')]]
            db.session.add_all(users)
            db.session.commit()
            hr, hr2, candidate = [u.id for u in users]
            yield dict(app=app, client=app.test_client(), hr=hr,
                       hr2=hr2, candidate=candidate)
        finally:
            db.session.remove()
            db.drop_all()


def login(data, who='hr', role=None):
    client = data['client']
    with client.session_transaction() as session:
        session.clear()
        if who != 'anonymous':
            session['user_id'] = data[who]
            session['role'] = role or ('candidate' if who == 'candidate' else 'hr')
    return client


def job(data, title, status='open'):
    row = create_job(data['hr'], title=title, department='BT',
                     location='Istanbul', work_type='hybrid',
                     short_description='Test', description='Web gelistirme',
                     requirements='Python SQL')
    if status != 'draft':
        publish_job(data['hr'], row.id)
    if status == 'closed':
        close_job(data['hr'], row.id)
    return row.id


@pytest.fixture
def populated(data):
    first = job(data, 'Yazılım Mühendisi')
    second = job(data, 'Java Developer', 'closed')
    third = job(data, 'Python Developer', 'draft')
    create_application(data['candidate'], first, cv_path='test/cv.pdf',
                       cv_original_name='cv.pdf')
    return dict(data, first=first, second=second, third=third)


def page(data, url):
    captured = []
    def record(sender, template, context, **extra):
        captured.append((template.name, context))
    with template_rendered.connected_to(record, data['app']):
        response = data['client'].get(url)
    assert response.status_code == 200
    assert response.headers['Cache-Control'] == 'private, no-store'
    assert captured[-1][0] == 'hr/reports.html'
    return response, captured[-1][1]


def csv_rows(response):
    assert response.status_code == 200
    assert response.mimetype == 'text/csv'
    assert response.headers['Cache-Control'] == 'private, no-store'
    assert response.headers['X-Content-Type-Options'] == 'nosniff'
    assert response.headers['Content-Disposition'].startswith('attachment;')
    assert response.data.startswith(b'\xef\xbb\xbf')
    return list(csv.DictReader(StringIO(response.data.decode('utf-8-sig')),
                               delimiter=';'))


@pytest.mark.parametrize('query', ['', '?job_id='])
def test_company_report(populated, query):
    d = populated
    login(d)
    response, context = page(d, '/hr/reports' + query)
    assert context['selected_job_id'] is None
    assert context['summary']['total_jobs'] == 3
    assert context['summary']['open_jobs'] == 1
    assert context['summary']['closed_jobs'] == 1
    assert context['summary']['draft_jobs'] == 1
    assert context['summary']['total_applications'] == 1
    assert context['summary']['received'] == 1
    assert [r['job_id'] for r in context['rows']] == [d['first'], d['second'], d['third']]
    assert 'Yazılım Mühendisi' in response.get_data(as_text=True)


@pytest.mark.parametrize('key,total', [('first', 1), ('second', 0), ('third', 0)])
def test_filtered_report(populated, key, total):
    d = populated
    login(d, 'hr2')
    _, context = page(d, f"/hr/reports?job_id={d[key]}")
    assert context['selected_job_id'] == d[key]
    assert context['summary']['total_jobs'] == 1
    assert context['summary']['total_applications'] == total
    assert [r['job_id'] for r in context['rows']] == [d[key]]


def test_empty_report(data):
    login(data)
    _, context = page(data, '/hr/reports')
    assert context['rows'] == []
    assert all(value == 0 for value in context['summary'].values())


@pytest.mark.parametrize('query', ['', '?job_id='])
def test_company_csv(populated, query):
    d = populated
    response = login(d).get('/hr/reports/csv' + query)
    rows = csv_rows(response)
    assert 'ESE_sirket_geneli_rapor.csv' in response.headers['Content-Disposition']
    assert [int(r['İlan ID']) for r in rows] == [d['first'], d['second'], d['third']]
    assert rows[0]['Pozisyon'] == 'Yazılım Mühendisi'
    assert rows[0]['Toplam Başvuru'] == '1'
    assert rows[0]['Başvuru Alındı'] == '1'
    assert [r['İlan Durumu'] for r in rows] == ['Açık', 'Kapalı', 'Taslak']


@pytest.mark.parametrize('key', ['first', 'second', 'third'])
def test_filtered_csv(populated, key):
    d = populated
    response = login(d, 'hr2').get(f"/hr/reports/csv?job_id={d[key]}")
    rows = csv_rows(response)
    assert f"ESE_ilan_{d[key]}_raporu.csv" in response.headers['Content-Disposition']
    assert [int(r['İlan ID']) for r in rows] == [d[key]]


def test_empty_csv(data):
    response = login(data).get('/hr/reports/csv')
    assert csv_rows(response) == []
    assert 'İlan ID;Pozisyon;' in response.data.decode('utf-8-sig')


@pytest.mark.parametrize('path', ['/hr/reports', '/hr/reports/csv'])
@pytest.mark.parametrize('value', ['abc', '0', '-1', '1.5', '2147483648'])
def test_invalid_filter(data, path, value):
    assert login(data).get(path, query_string={'job_id': value}).status_code == 400


@pytest.mark.parametrize('path', ['/hr/reports', '/hr/reports/csv'])
def test_missing_job(data, path):
    assert login(data).get(path + '?job_id=999999').status_code == 404


@pytest.mark.parametrize('path', ['/hr/reports', '/hr/reports/csv'])
@pytest.mark.parametrize('who', ['anonymous', 'candidate'])
def test_unauthorized(data, path, who):
    response = login(data, who).get(path)
    assert response.status_code == (302 if who == 'anonymous' else 403)
    if who == 'anonymous':
        assert urlsplit(response.headers['Location']).path == '/login'
    assert 'Content-Disposition' not in response.headers


@pytest.mark.parametrize('path', ['/hr/reports', '/hr/reports/csv'])
def test_forged_role(data, path):
    response = login(data, 'candidate', role='hr').get(path)
    assert response.status_code == 302
    assert urlsplit(response.headers['Location']).path == '/login'


@pytest.mark.parametrize('path', ['/hr/reports', '/hr/reports/csv'])
def test_post_not_allowed(data, path):
    assert login(data).post(path).status_code == 405