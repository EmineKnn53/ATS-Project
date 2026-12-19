"""ESE ATS raporlama servis katmani."""

import csv
from io import StringIO

from sqlalchemy import func, select

from extensions import db
from models import Application, Interview, JobPosting, User


class ReportServiceError(ValueError):
    """Raporlama is kurali ihlali."""


STATUS_LABELS = {
    'received': 'Başvuru Alındı',
    'under_review': 'İnceleniyor',
    'interview': 'Mülakat',
    'accepted': 'Kabul Edildi',
    'rejected': 'Reddedildi',
    'withdrawn': 'Geri Çekildi',
}


def _require_hr(hr_id):
    if type(hr_id) is not int or hr_id <= 0:
        raise ReportServiceError('Gecersiz IK numarasi.')
    user = db.session.get(User, hr_id)
    if user is None or user.role != 'hr':
        raise ReportServiceError('Bu islemi yalnizca IK yapabilir.')


def get_report(hr_id, *, job_id=None):
    """Sirket geneli veya ilana ozel guncel istatistikleri getirir."""
    _require_hr(hr_id)
    jobs_stmt = select(JobPosting.id, JobPosting.title, JobPosting.status)
    if job_id is not None:
        if type(job_id) is not int or job_id <= 0:
            raise ReportServiceError('Gecersiz ilan numarasi.')
        jobs_stmt = jobs_stmt.where(JobPosting.id == job_id)
    jobs = db.session.execute(jobs_stmt.order_by(JobPosting.id)).all()
    if job_id is not None and not jobs:
        raise ReportServiceError('Ilan bulunamadi.')

    counts_stmt = select(
        Application.job_posting_id, Application.status,
        func.count(Application.id),
    ).group_by(Application.job_posting_id, Application.status)
    interviews_stmt = select(
        Application.job_posting_id, Interview.status,
        func.count(Interview.id),
    ).join(Application, Interview.application_id == Application.id).group_by(
        Application.job_posting_id, Interview.status
    )
    if job_id is not None:
        counts_stmt = counts_stmt.where(Application.job_posting_id == job_id)
        interviews_stmt = interviews_stmt.where(Application.job_posting_id == job_id)
    counts = {(j, s): n for j, s, n in db.session.execute(counts_stmt)}
    interviews = {(j, s): n for j, s, n in db.session.execute(interviews_stmt)}
    rows = []
    for job in jobs:
        row = {'job_id': job.id, 'title': job.title, 'job_status': job.status}
        row.update({s: counts.get((job.id, s), 0) for s in STATUS_LABELS})
        row['total_applications'] = sum(row[s] for s in STATUS_LABELS)
        row['scheduled_interviews'] = interviews.get((job.id, 'scheduled'), 0)
        row['completed_interviews'] = interviews.get((job.id, 'completed'), 0)
        rows.append(row)
    keys = [*STATUS_LABELS, 'total_applications', 'scheduled_interviews',
            'completed_interviews']
    summary = {key: sum(row[key] for row in rows) for key in keys}
    summary['total_jobs'] = len(rows)
    for status in ('draft', 'open', 'closed'):
        summary[f'{status}_jobs'] = sum(row['job_status'] == status for row in rows)
    return {'job_id': job_id, 'summary': summary, 'rows': rows}


def _csv_safe(value):
    """Excel formulu olarak yorumlanabilecek metinleri etkisizlestirir."""
    if isinstance(value, str) and (
        value.lstrip().startswith(('=', '+', '-', '@'))
        or value.startswith(('\t', '\r', '\n'))
    ):
        return "'" + value
    return value


def export_report_csv(hr_id, *, job_id=None):
    """Raporu Turkce baslikli, UTF-8 BOM iceren CSV olarak uretir."""
    report = get_report(hr_id, job_id=job_id)
    output = StringIO(newline='')
    writer = csv.writer(output, delimiter=';')
    writer.writerow(['İlan ID', 'Pozisyon', 'İlan Durumu', 'Toplam Başvuru',
                     *STATUS_LABELS.values(), 'Planlanan Mülakat',
                     'Tamamlanan Mülakat'])
    labels = {'draft': 'Taslak', 'open': 'Açık', 'closed': 'Kapalı'}
    for row in report['rows']:
        writer.writerow([row['job_id'], _csv_safe(row['title']),
                         labels[row['job_status']], row['total_applications'],
                         *(row[s] for s in STATUS_LABELS),
                         row['scheduled_interviews'], row['completed_interviews']])
    return output.getvalue().encode('utf-8-sig')