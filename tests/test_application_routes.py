"""ESE ATS aday basvuru HTTP rota ve guvenlik testleri."""
from io import BytesIO
from unittest.mock import Mock
from itsdangerous import URLSafeTimedSerializer
import pytest
from app import create_app
from extensions import db
from models import User, Application, ApplicationStatusHistory
from services.job_service import create_job, publish_job, close_job
from services.application_service import create_application, ApplicationServiceError
from services.cv_service import CVServiceError, validate_cv

PDF = b'%PDF-1.4\nTest PDF\n%%EOF'


@pytest.fixture
def data(monkeypatch):
    app = create_app({'TESTING': True, 'SECRET_KEY': 'route-test-only',
                      'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
                      'WTF_CSRF_ENABLED': True})
    def fake_upload(candidate_id, file):
        name, content = validate_cv(file)
        return f'{candidate_id}/new.pdf', name
    upload = Mock(side_effect=fake_upload)
    download = Mock(return_value=PDF)
    delete = Mock()
    monkeypatch.setattr('app.upload_cv', upload)
    monkeypatch.setattr('app.download_cv', download)
    monkeypatch.setattr('app.delete_cv', delete)
    with app.app_context():
        db.create_all()
        try:
            users = [User(first_name=role, last_name='Test', email=f'{name}@routes.example',
                          password_hash='test_hash', role=role)
                     for name, role in [('hr','hr'), ('one','candidate'), ('two','candidate')]]
            db.session.add_all(users)
            db.session.commit()
            hr, one, two = [u.id for u in users]
            jobs = []
            for title in ['Python Developer', 'Java Developer', 'Draft Developer', 'Closed Developer']:
                jobs.append(create_job(hr, title=title, department='IT', location='Istanbul',
                    work_type='hybrid', short_description='Test', description='Test description',
                    requirements='Python SQL').id)
            for j in (jobs[0], jobs[1], jobs[3]):
                publish_job(hr, j)
            close_job(hr, jobs[3])
            a = create_application(one, jobs[0], cv_path=f'{one}/old.pdf',
                                   cv_original_name='old.pdf', cover_letter='Original letter')
            b = create_application(two, jobs[1], cv_path=f'{two}/other.pdf',
                                   cv_original_name='other.pdf', cover_letter='Other letter')
            yield dict(client=app.test_client(), hr=hr, one=one, two=two, jobs=jobs,
                       a=a.id, b=b.id, upload=upload, download=download, delete=delete)
        finally:
            db.session.remove()
            db.drop_all()


def login(data, who='one'):
    client = data['client']
    with client.session_transaction() as s:
        s.clear()
        s['user_id'] = data[who]
        s['role'] = 'hr' if who == 'hr' else 'candidate'
        s['csrf_token'] = 'test-session-csrf'
    token = URLSafeTimedSerializer('route-test-only', salt='wtf-csrf-token').dumps('test-session-csrf')
    return client, token


def post(client, path, token, **fields):
    return client.post(path, data={'csrf_token': token, **fields})


def path(data, suffix=''):
    return f"/applications/{data['a']}{suffix}"


def record(data):
    db.session.expire_all()
    return db.session.get(Application, data['a'])


def history(data):
    return ApplicationStatusHistory.query.filter_by(application_id=data['a']).count()


def test_apply_form(data):
    c, _ = login(data)
    assert c.get(f"/jobs/{data['jobs'][1]}/apply").status_code == 200


def test_apply_success(data):
    c, t = login(data)
    j = data['jobs'][1]
    r = post(c, f'/jobs/{j}/apply', t, cv=(BytesIO(PDF),'new.pdf'), cover_letter=' New letter ')
    assert r.status_code == 302
    assert r.headers['Location'].endswith(f'/jobs/{j}')
    a = Application.query.filter_by(candidate_id=data['one'], job_posting_id=j).one()
    assert a.status == 'received' and a.cover_letter == 'New letter'
    assert a.cv_original_name == 'new.pdf'
    assert ApplicationStatusHistory.query.filter_by(application_id=a.id, new_status='received').count() == 1
    data['delete'].assert_not_called()


@pytest.mark.parametrize('index', [2,3])
@pytest.mark.parametrize('method', ['GET','POST'])
def test_hidden_job(data, index, method):
    c,t = login(data)
    r = c.open(f"/jobs/{data['jobs'][index]}/apply", method=method, data={'csrf_token':t})
    assert r.status_code == 404
    data['upload'].assert_not_called()


@pytest.mark.parametrize('method', ['GET','POST'])
def test_duplicate(data, method):
    c,t = login(data)
    r = c.open(f"/jobs/{data['jobs'][0]}/apply", method=method, data={'csrf_token':t})
    assert r.status_code == 302
    assert Application.query.count() == 2
    data['upload'].assert_not_called()


@pytest.mark.parametrize('filename,content', [('bad.txt',PDF),('bad.pdf',b'bad'),('empty.pdf',b'')])
def test_invalid_cv(data, filename, content):
    c,t = login(data)
    r = post(c,f"/jobs/{data['jobs'][1]}/apply",t,cv=(BytesIO(content),filename))
    assert r.status_code == 200
    assert Application.query.count() == 2


def test_missing_cv(data):
    c,t = login(data)
    assert post(c,f"/jobs/{data['jobs'][1]}/apply",t).status_code == 200
    assert Application.query.count() == 2


def test_failed_create_cleans_upload(data, monkeypatch):
    c,t = login(data)
    monkeypatch.setattr('app.create_application', Mock(side_effect=ApplicationServiceError('Test error')))
    assert post(c,f"/jobs/{data['jobs'][1]}/apply",t,cv=(BytesIO(PDF),'new.pdf')).status_code == 200
    data['delete'].assert_called_once_with(f"{data['one']}/new.pdf")
    assert Application.query.count() == 2


def test_list_own_only(data):
    c,_ = login(data)
    r = c.get('/applications')
    assert r.status_code == 200
    assert 'Python Developer' in r.get_data(as_text=True)
    assert 'Java Developer' not in r.get_data(as_text=True)
    assert r.headers['Cache-Control'] == 'private, no-store'


def test_detail(data):
    c,_ = login(data)
    r = c.get(path(data))
    assert r.status_code == 200
    assert 'old.pdf' in r.get_data(as_text=True)
    assert r.headers['Cache-Control'] == 'private, no-store'


def test_cv(data):
    c,_ = login(data)
    r = c.get(path(data,'/cv'))
    assert r.status_code == 200 and r.data == PDF
    assert r.mimetype == 'application/pdf'
    assert r.headers['Cache-Control'] == 'private, no-store'
    assert r.headers['X-Content-Type-Options'] == 'nosniff'
    assert r.headers['Referrer-Policy'] == 'no-referrer'
    data['download'].assert_called_once_with(f"{data['one']}/old.pdf")


def test_cv_storage_failure(data):
    c,_ = login(data)
    data['download'].side_effect = CVServiceError('Test error')
    assert c.get(path(data,'/cv')).status_code == 502


@pytest.mark.parametrize('suffix',['','/cv','/edit'])
def test_other_candidate_get(data,suffix):
    c,_ = login(data,'two')
    assert c.get(path(data,suffix)).status_code == 404
    data['download'].assert_not_called()


@pytest.mark.parametrize('suffix',['/edit','/withdraw'])
def test_other_candidate_valid_csrf_post(data,suffix):
    c,t = login(data,'two')
    assert post(c,path(data,suffix),t,cover_letter='Forbidden').status_code == 404
    assert record(data).status == 'received' and record(data).cover_letter == 'Original letter'
    assert history(data) == 1
    data['upload'].assert_not_called()
    data['delete'].assert_not_called()


@pytest.mark.parametrize('suffix',['','/cv','/edit'])
def test_hr_get(data,suffix):
    c,_ = login(data,'hr')
    assert c.get(path(data,suffix)).status_code == 403
    data['download'].assert_not_called()


@pytest.mark.parametrize('suffix',['/edit','/withdraw'])
def test_hr_valid_csrf_post(data,suffix):
    c,t = login(data,'hr')
    assert post(c,path(data,suffix),t,cover_letter='Forbidden').status_code == 403
    assert record(data).status == 'received' and record(data).cover_letter == 'Original letter'
    assert history(data) == 1


@pytest.mark.parametrize('suffix',['','/cv','/edit'])
def test_anonymous_get(data,suffix):
    r = data['client'].get(path(data,suffix))
    assert r.status_code == 302 and r.headers['Location'].endswith('/login')


@pytest.mark.parametrize('suffix',['/edit','/withdraw'])
def test_anonymous_post(data,suffix):
    r = data['client'].post(path(data,suffix))
    assert r.status_code == 302 and r.headers['Location'].endswith('/login')


@pytest.mark.parametrize('target',['apply','edit','withdraw'])
@pytest.mark.parametrize('token',[None,'invalid'])
def test_csrf_rejected(data,target,token):
    c,_ = login(data)
    url = f"/jobs/{data['jobs'][1]}/apply" if target == 'apply' else path(data,'/'+target)
    r = c.post(url,data={} if token is None else {'csrf_token':token})
    assert r.status_code == 400
    assert Application.query.count() == 2 and record(data).status == 'received'
    assert history(data) == 1
    data['upload'].assert_not_called()


def test_withdraw_get_not_allowed(data):
    c,_ = login(data)
    assert c.get(path(data,'/withdraw')).status_code == 405


@pytest.mark.parametrize('status',['received','under_review'])
def test_withdraw_success(data,status):
    a = record(data)
    a.status = status
    db.session.commit()
    c,t = login(data)
    r = post(c,path(data,'/withdraw'),t)
    assert r.status_code == 303
    assert record(data).status == 'withdrawn'
    assert history(data) == 2
    assert ApplicationStatusHistory.query.filter_by(application_id=data['a'],old_status=status,new_status='withdrawn').count() == 1
    data['delete'].assert_not_called()


@pytest.mark.parametrize('status',['interview','accepted','rejected','withdrawn'])
def test_withdraw_forbidden_status(data,status):
    record(data).status = status
    db.session.commit()
    c,t = login(data)
    assert post(c,path(data,'/withdraw'),t).status_code == 303
    assert record(data).status == status and history(data) == 1


def test_edit_form(data):
    c,_ = login(data)
    r = c.get(path(data,'/edit'))
    assert r.status_code == 200
    assert 'Original letter' in r.get_data(as_text=True)
    assert r.headers['Cache-Control'] == 'private, no-store'


@pytest.mark.parametrize('letter',['Updated letter',''])
def test_edit_letter(data,letter):
    c,t = login(data)
    original_date = record(data).applied_at
    assert post(c,path(data,'/edit'),t,cover_letter=letter).status_code == 303
    a = record(data)
    assert a.cover_letter == (letter or None)
    assert a.cv_original_name == 'old.pdf' and a.applied_at == original_date
    assert a.status == 'received' and history(data) == 1
    data['upload'].assert_not_called()
    data['delete'].assert_not_called()


def test_edit_cv(data):
    c,t = login(data)
    assert post(c,path(data,'/edit'),t,cv=(BytesIO(PDF),'new.pdf')).status_code == 303
    assert record(data).cv_original_name == 'new.pdf'
    assert record(data).cover_letter == 'Original letter'
    data['delete'].assert_called_once_with(f"{data['one']}/old.pdf")
    assert history(data) == 1


def test_edit_invalid_cv(data):
    c,t = login(data)
    assert post(c,path(data,'/edit'),t,cv=(BytesIO(b'bad'),'bad.pdf'),cover_letter='Changed').status_code == 200
    assert record(data).cv_original_name == 'old.pdf' and record(data).cover_letter == 'Original letter'
    data['delete'].assert_not_called()


def test_edit_failure_cleans_new_cv(data,monkeypatch):
    c,t = login(data)
    monkeypatch.setattr('app.update_candidate_application',Mock(side_effect=ApplicationServiceError('Test error')))
    assert post(c,path(data,'/edit'),t,cv=(BytesIO(PDF),'new.pdf')).status_code == 200
    data['delete'].assert_called_once_with(f"{data['one']}/new.pdf")
    assert record(data).cv_original_name == 'old.pdf'


@pytest.mark.parametrize('status',['under_review','interview','accepted','rejected','withdrawn'])
@pytest.mark.parametrize('method',['GET','POST'])
def test_edit_forbidden_status(data,status,method):
    record(data).status = status
    db.session.commit()
    c,t = login(data)
    r = c.open(path(data,'/edit'),method=method,data={'csrf_token':t,'cover_letter':'Forbidden'})
    assert r.status_code == 403
    assert record(data).cover_letter == 'Original letter'
    data['upload'].assert_not_called()


def test_apply_without_cover_letter(data):
    c, t = login(data)
    j = data['jobs'][1]
    r = post(c, f'/jobs/{j}/apply', t, cv=(BytesIO(PDF), 'new.pdf'))
    assert r.status_code == 302
    a = Application.query.filter_by(candidate_id=data['one'], job_posting_id=j).one()
    assert a.cover_letter is None
    assert a.status == 'received'


def test_oversized_cv(data):
    c, t = login(data)
    content = b'%PDF-1.4\n' + b'x' * (5 * 1024 * 1024)
    r = post(c, f"/jobs/{data['jobs'][1]}/apply", t,
             cv=(BytesIO(content), 'large.pdf'))
    assert r.status_code == 200
    assert Application.query.count() == 2
    data['delete'].assert_not_called()


def test_upload_service_failure(data):
    c, t = login(data)
    data['upload'].side_effect = CVServiceError('Test upload failure')
    r = post(c, f"/jobs/{data['jobs'][1]}/apply", t,
             cv=(BytesIO(PDF), 'new.pdf'))
    assert r.status_code == 200
    assert Application.query.count() == 2
    data['delete'].assert_not_called()


def test_reapply_after_withdrawal(data):
    c, t = login(data)
    assert post(c, path(data, '/withdraw'), t).status_code == 303
    r = post(c, f"/jobs/{data['jobs'][0]}/apply", t,
             cv=(BytesIO(PDF), 'new.pdf'))
    assert r.status_code == 302
    assert record(data).status == 'withdrawn'
    assert Application.query.count() == 2
    data['upload'].assert_not_called()


def test_closed_job_application_remains_accessible(data):
    close_job(data['hr'], data['jobs'][0])
    c, _ = login(data)
    assert c.get(path(data)).status_code == 200
    assert c.get(path(data, '/cv')).status_code == 200
    assert record(data).status == 'received'


@pytest.mark.parametrize('suffix', ['', '/cv', '/edit'])
def test_missing_application_get(data, suffix):
    c, _ = login(data)
    assert c.get('/applications/999999' + suffix).status_code == 404
    data['download'].assert_not_called()


@pytest.mark.parametrize('who', ['anonymous', 'hr'])
@pytest.mark.parametrize('method', ['GET', 'POST'])
def test_apply_access_denied(data, who, method):
    c = data['client'] if who == 'anonymous' else login(data, 'hr')[0]
    r = c.open(f"/jobs/{data['jobs'][1]}/apply", method=method)
    assert r.status_code == (302 if who == 'anonymous' else 403)
    if who == 'anonymous':
        assert r.headers['Location'].endswith('/login')
    assert Application.query.count() == 2
    data['upload'].assert_not_called()