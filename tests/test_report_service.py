"""ESE ATS raporlama servisi icin izole SQLite testleri."""
import csv
from datetime import datetime, timedelta
from io import StringIO

import pytest

from app import create_app
from extensions import db
from models import User
from services import interview_service
from services.application_service import (
    create_application, update_hr_application_status, withdraw_application,
)
from services.job_service import create_job, publish_job, close_job
from services.report_service import (
    ReportServiceError, STATUS_LABELS, get_report, export_report_csv, _csv_safe,
)


@pytest.fixture
def accounts(monkeypatch):
    app = create_app({
        'TESTING': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'WTF_CSRF_ENABLED': False,
    })
    clock = [datetime(2030, 1, 1, 9)]
    monkeypatch.setattr(interview_service, '_utc_now', lambda: clock[0])
    with app.app_context():
        assert db.engine.url.database == ':memory:'
        db.create_all()
        try:
            users = [User(first_name=key, last_name='Test',
                          email=f'{key}@report.example', password_hash='test_hash',
                          role='hr' if key.startswith('hr') else 'candidate')
                     for key in ['hr', 'hr2', *[f'c{i}' for i in range(6)]]]
            db.session.add_all(users)
            db.session.commit()
            yield {**{u.first_name: u.id for u in users}, 'clock': clock}
        finally:
            db.session.remove()
            db.drop_all()


def job(a, title='Python Developer', status='open'):
    j = create_job(a['hr'], title=title, department='BT', location='Istanbul',
                   work_type='hybrid', short_description='Test',
                   description='Web gelistirme', requirements='Python SQL')
    if status != 'draft':
        publish_job(a['hr'], j.id)
    if status == 'closed':
        close_job(a['hr'], j.id)
    return j.id


@pytest.fixture
def populated(accounts):
    a = accounts
    first = job(a, 'Yazılım Mühendisi')
    second = job(a, 'Java Developer')
    draft = job(a, 'Taslak Developer', 'draft')
    closed = job(a, 'Kapali Developer', 'closed')
    for index, status in enumerate(STATUS_LABELS):
        candidate = a[f'c{index}']
        application = create_application(candidate, first, cv_path=f'{index}/cv.pdf',
                                         cv_original_name='cv.pdf')
        if status == 'withdrawn':
            withdraw_application(candidate, application.id)
        elif status != 'received':
            update_hr_application_status(a['hr'], application.id, 'under_review')
            if status in ('interview', 'accepted'):
                slot = datetime(2030, 1, 2, 10) + timedelta(hours=index)
                i = interview_service.schedule_interview(a['hr'], application.id,
                                                         scheduled_at=slot)
                if status == 'accepted':
                    a['clock'][0] = slot
                    interview_service.complete_interview(a['hr'], i.id, result='positive')
            elif status == 'rejected':
                update_hr_application_status(a['hr'], application.id, 'rejected')
    create_application(a['c0'], second, cv_path='other/cv.pdf', cv_original_name='cv.pdf')
    return a, first, second, draft, closed


def test_empty_report(accounts):
    report = get_report(accounts['hr'])
    assert report['job_id'] is None
    assert report['rows'] == []
    assert all(value == 0 for value in report['summary'].values())


def test_company_totals(populated):
    a, first, second, draft, closed = populated
    report = get_report(a['hr'])
    assert report['summary'] == {
        'received': 2, 'under_review': 1, 'interview': 1, 'accepted': 1,
        'rejected': 1, 'withdrawn': 1, 'total_applications': 7,
        'scheduled_interviews': 1, 'completed_interviews': 1,
        'total_jobs': 4, 'draft_jobs': 1, 'open_jobs': 2, 'closed_jobs': 1,
    }
    assert [r['job_id'] for r in report['rows']] == [first, second, draft, closed]


def test_job_scope(populated):
    a, first, *_ = populated
    report = get_report(a['hr'], job_id=first)
    assert report['job_id'] == first
    assert len(report['rows']) == 1
    row = report['rows'][0]
    assert row['title'] == 'Yazılım Mühendisi'
    assert row['job_status'] == 'open'
    for status in STATUS_LABELS:
        assert row[status] == report['summary'][status] == 1
    assert row['total_applications'] == 6
    assert report['summary']['total_jobs'] == 1
    assert report['summary']['scheduled_interviews'] == 1
    assert report['summary']['completed_interviews'] == 1


@pytest.mark.parametrize('index,status', [(3, 'draft'), (4, 'closed')])
def test_job_without_applications(populated, index, status):
    report = get_report(populated[0]['hr'], job_id=populated[index])
    assert report['rows'][0]['job_status'] == status
    assert report['summary'][f'{status}_jobs'] == 1
    for key in [*STATUS_LABELS, 'total_applications', 'scheduled_interviews', 'completed_interviews']:
        assert report['summary'][key] == report['rows'][0][key] == 0


def test_shared_hr_access(populated):
    a = populated[0]
    assert get_report(a['hr']) == get_report(a['hr2'])


@pytest.mark.parametrize('operation', [get_report, export_report_csv])
@pytest.mark.parametrize('actor', [None, True, '1', 0, -1, 999999, 'candidate'])
def test_invalid_actor(accounts, operation, actor):
    if actor == 'candidate':
        actor = accounts['c0']
    with pytest.raises(ReportServiceError):
        operation(actor)


@pytest.mark.parametrize('operation', [get_report, export_report_csv])
@pytest.mark.parametrize('job_id', [True, '1', 0, -1, 999999, 1.5])
def test_invalid_job(accounts, operation, job_id):
    with pytest.raises(ReportServiceError):
        operation(accounts['hr'], job_id=job_id)


HEADER = ['İlan ID', 'Pozisyon', 'İlan Durumu', 'Toplam Başvuru',
          'Başvuru Alındı', 'İnceleniyor', 'Mülakat', 'Kabul Edildi',
          'Reddedildi', 'Geri Çekildi', 'Planlanan Mülakat', 'Tamamlanan Mülakat']


def parse_csv(raw):
    assert raw.startswith(b'\xef\xbb\xbf')
    return list(csv.reader(StringIO(raw.decode('utf-8-sig')), delimiter=';'))


def test_empty_csv(accounts):
    assert parse_csv(export_report_csv(accounts['hr'])) == [HEADER]


def test_company_csv(populated):
    a, first, second, draft, closed = populated
    rows = parse_csv(export_report_csv(a['hr']))
    assert rows[0] == HEADER
    assert rows[1] == [str(first), 'Yazılım Mühendisi', 'Açık', '6', *(['1'] * 8)]
    assert rows[2] == [str(second), 'Java Developer', 'Açık', '1', '1', *(['0'] * 7)]
    assert rows[3] == [str(draft), 'Taslak Developer', 'Taslak', *(['0'] * 9)]
    assert rows[4] == [str(closed), 'Kapali Developer', 'Kapalı', *(['0'] * 9)]
    assert len(rows) == 5


def test_job_csv(populated):
    a, first, *_ = populated
    rows = parse_csv(export_report_csv(a['hr'], job_id=first))
    assert rows == [HEADER, [str(first), 'Yazılım Mühendisi', 'Açık', '6', *(['1'] * 8)]]


@pytest.mark.parametrize('value', ['=1+1', '+1', '-1', '@SUM(1)', '  =1', '\ttext', '\rtext', '\ntext'])
def test_csv_formula_safety(value):
    assert _csv_safe(value) == "'" + value


@pytest.mark.parametrize('value', ['Yazılım Mühendisi', 'Normal; metin', 'Python', '', 42, None])
def test_csv_safe_values(value):
    assert _csv_safe(value) == value


def test_csv_escaping_in_export(accounts):
    title = '=Test; "Python"'
    j = job(accounts, title)
    rows = parse_csv(export_report_csv(accounts['hr'], job_id=j))
    assert rows[1][1] == "'" + title
    assert len(rows[1]) == len(HEADER)