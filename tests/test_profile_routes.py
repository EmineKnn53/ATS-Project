"""Aday profil rotalarının güvenlik ve işlev testleri."""
import re
from html import unescape

import pytest
from werkzeug.security import check_password_hash
from app import create_app
from extensions import db
from models import User, RecoveryCode
from services.auth_service import register_candidate


@pytest.fixture
def client():
    app = create_app({
        'TESTING': True,
        'SECRET_KEY': 'profile-test-only',
        'WTF_CSRF_ENABLED': True,
        'SQLALCHEMY_DATABASE_URI': 'sqlite:///:memory:',
        'SESSION_COOKIE_SECURE': False,
    })
    with app.app_context():
        db.create_all()
        for name, email in [('Aday', 'aday@example.com'),
                            ('Diger', 'diger@example.com')]:
            register_candidate(name, 'Test', email, 'Guvenli123')
        db.session.add(User(first_name='Test', last_name='Yetkili',
                            email='ik@example.com', role='hr',
                            password_hash='unused-test-hash'))
        db.session.commit()
    try:
        yield app.test_client()
    finally:
        with app.app_context():
            db.session.remove()
            db.drop_all()


def login(client, email='aday@example.com'):
    with client.application.app_context():
        user = User.query.filter_by(email=email).one()
        uid, role = user.id, user.role
    with client.session_transaction() as session:
        session['user_id'] = uid
        session['role'] = role
    return uid


def token(client):
    response = client.get('/profile')
    assert response.status_code == 200
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"',
                      response.get_data(as_text=True))
    assert match is not None
    return unescape(match.group(1))


def post(client, path, data):
    return client.post(path, data={**data, 'csrf_token': token(client)})


def snapshot(client, email='aday@example.com'):
    with client.application.app_context():
        user = User.query.filter_by(email=email).one()
        code = RecoveryCode.query.filter_by(user_id=user.id).one()
        return (user.first_name, user.last_name, user.email, user.role,
                user.password_hash, code.code_hash, code.is_used)


@pytest.mark.parametrize('path,method', [('/profile','get'),
    ('/profile/update','post'), ('/profile/password','post')])
def test_anonymous(client, path, method):
    response = getattr(client, method)(path)
    assert response.status_code == 302
    assert '/login' in response.headers['Location']


@pytest.mark.parametrize('path,method', [('/profile','get'),
    ('/profile/update','post'), ('/profile/password','post')])
def test_hr_forbidden(client, path, method):
    login(client, 'ik@example.com')
    assert getattr(client, method)(path).status_code == 403


def test_profile_page(client):
    login(client)
    response = client.get('/profile')
    assert response.status_code == 200
    assert 'aday@example.com' in response.get_data(as_text=True)
    assert 'no-store' in response.headers['Cache-Control']


@pytest.mark.parametrize('path', ['/profile/update','/profile/password'])
def test_get_mutation_forbidden(client, path):
    login(client)
    assert client.get(path).status_code == 405


@pytest.mark.parametrize('path', ['/profile/update','/profile/password'])
@pytest.mark.parametrize('csrf', [None, 'invalid'])
def test_csrf_rejected(client, path, csrf):
    login(client)
    token(client)
    before = snapshot(client)
    data = dict(first_name='Yeni', last_name='Soyad',
                current_password='Guvenli123', new_password='Yeni12345',
                confirm_password='Yeni12345')
    if csrf is not None:
        data['csrf_token'] = csrf
    assert client.post(path, data=data).status_code == 400
    assert snapshot(client) == before


def test_update_success(client):
    login(client)
    before = snapshot(client)
    response = post(client, '/profile/update',
                    dict(first_name='  Yeni  ', last_name='Soyad'))
    assert response.status_code == 303
    assert response.headers['Location'].endswith('/profile')
    assert snapshot(client) == ('Yeni', 'Soyad', *before[2:])
    assert 'Yeni Soyad' in client.get('/profile').get_data(as_text=True)


@pytest.mark.parametrize('first,last', [('', 'Test'), ('A','Test'),
    ('A'*101,'Test'), ('Test',''), ('Test','B'), ('Test','B'*101)])
def test_invalid_names(client, first, last):
    login(client)
    before = snapshot(client)
    response = post(client, '/profile/update',
                    dict(first_name=first, last_name=last))
    assert response.status_code == 200
    assert snapshot(client) == before


def test_forged_fields(client):
    other_id = login(client, 'diger@example.com')
    other = snapshot(client, 'diger@example.com')
    login(client)
    before = snapshot(client)
    response = post(client, '/profile/update', dict(first_name='Yeni',
        last_name='Soyad', email='fake@example.com', role='hr',
        user_id=other_id, candidate_id=other_id))
    assert response.status_code == 303
    assert snapshot(client) == ('Yeni','Soyad', *before[2:])
    assert snapshot(client, 'diger@example.com') == other


def test_password_success(client):
    uid = login(client)
    before = snapshot(client)
    response = post(client, '/profile/password', dict(
        current_password='Guvenli123', new_password='Yeni12345',
        confirm_password='Yeni12345'))
    assert response.status_code == 303
    after = snapshot(client)
    assert check_password_hash(after[4], 'Yeni12345')
    assert not check_password_hash(after[4], 'Guvenli123')
    assert after[:4] == before[:4]
    assert after[5:] == before[5:]
    with client.session_transaction() as session:
        assert session['user_id'] == uid
        assert session['role'] == 'candidate'
    assert client.get('/profile').status_code == 200


@pytest.mark.parametrize('current,new,confirm', [
    ('Yanlis123','Yeni12345','Yeni12345'),
    ('','Yeni12345','Yeni12345'),
    ('Guvenli123','A1','A1'),
    ('Guvenli123','abcdefgh','abcdefgh'),
    ('Guvenli123','12345678','12345678'),
    ('Guvenli123','Yeni12345','Farkli123'),
    ('Guvenli123','Yeni12345',''),
])
def test_invalid_password(client, current, new, confirm):
    login(client)
    before = snapshot(client)
    response = post(client, '/profile/password', dict(
        current_password=current, new_password=new, confirm_password=confirm))
    assert response.status_code == 200
    assert snapshot(client) == before