"""Aday profil formlarının doğrulama testleri."""

import pytest
from flask import Flask
from werkzeug.datastructures import MultiDict

from forms import PasswordChangeForm, ProfileUpdateForm


@pytest.fixture
def context():
    app = Flask(__name__)
    app.config.update(TESTING=True, SECRET_KEY='profile-test-only',
                      WTF_CSRF_ENABLED=False)
    with app.test_request_context('/'):
        yield


def profile(**changes):
    data = {'first_name': 'Emine', 'last_name': 'Kenan'}
    data.update(changes)
    return ProfileUpdateForm(formdata=MultiDict(data))


def password(**changes):
    data = {'current_password': 'OldPass123',
            'new_password': 'NewPass123',
            'confirm_password': 'NewPass123'}
    data.update(changes)
    return PasswordChangeForm(formdata=MultiDict(data))


def test_valid_profile(context):
    assert profile().validate()


def test_names_are_trimmed(context):
    form = profile(first_name='  Emine  ', last_name='  Kenan  ')
    assert form.validate()
    assert form.first_name.data == 'Emine'
    assert form.last_name.data == 'Kenan'


@pytest.mark.parametrize('field', ['first_name', 'last_name'])
@pytest.mark.parametrize('value', ['', '   ', 'A', 'A' * 101])
def test_invalid_names(context, field, value):
    form = profile(**{field: value})
    assert not form.validate()
    assert form[field].errors


@pytest.mark.parametrize('field', ['first_name', 'last_name'])
@pytest.mark.parametrize('length', [2, 100])
def test_name_boundaries(context, field, length):
    assert profile(**{field: 'A' * length}).validate()


def test_unicode_names(context):
    assert profile(first_name='Çağla', last_name='Şahin').validate()


def test_sensitive_fields_not_defined(context):
    form = profile(email='other@example.com', role='hr', user_id='99')
    assert form.validate()
    assert not {'email', 'role', 'user_id'}.intersection(form.data)


def test_valid_password(context):
    assert password().validate()


@pytest.mark.parametrize('field', ['current_password', 'new_password',
                                   'confirm_password'])
def test_required_password_fields(context, field):
    form = password(**{field: ''})
    assert not form.validate()
    assert form[field].errors


@pytest.mark.parametrize('value', ['Abc1234', 'abcdefgh', '12345678',
                                   '        ', '!!!!!!!!'])
def test_invalid_new_password(context, value):
    form = password(new_password=value, confirm_password=value)
    assert not form.validate()
    assert form.new_password.errors


def test_minimum_password_length(context):
    assert password(new_password='Abc12345',
                    confirm_password='Abc12345').validate()


def test_password_mismatch(context):
    form = password(confirm_password='Different123')
    assert not form.validate()
    assert form.confirm_password.errors


def test_current_password_not_trimmed(context):
    form = password(current_password=' OldPass123 ')
    assert form.validate()
    assert form.current_password.data == ' OldPass123 '