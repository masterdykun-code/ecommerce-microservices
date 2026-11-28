from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app import mail
from app.models import AuthAudit, EmailCode, User
from app.recovery import code_key
from app.security import password_hash


@pytest.fixture
def account(client, credentials):
    user = client.post('/auth/register', json=credentials).json()
    token = client.post('/auth/login', json=credentials).json()['access_token']
    return user, {'Authorization': 'Bearer '+token}


@pytest.fixture
def delivery(monkeypatch):
    messages = []
    monkeypatch.setenv('SMTP_HOST', 'smtp.test')
    monkeypatch.setenv('SMTP_FROM', 'shop@example.com')
    monkeypatch.setattr(mail, 'send_code', lambda email, code, purpose: messages.append((email, code, purpose)))
    return messages


def test_profile_update_persists_only_owner_fields_and_is_readable_after_login(client, credentials, account, session_factory):
    owner, headers = account
    other = client.post('/auth/register', json={**credentials,'email':'other-profile@example.com'}).json()
    sent=client.post('/auth/phone/request-code',headers=headers,json={'phone':'0912345678'}).json()
    code=client.get('/auth/phone/test-message',headers=headers).json()['code']
    assert client.post('/auth/phone/verify',headers=headers,json={'phone':sent['phone'],'challenge_id':sent['challenge_id'],'code':code}).status_code==200
    result = client.patch('/auth/me', headers=headers, json={'full_name':'  Nguyễn An  ','phone':'+84 912 345 678','date_of_birth':'2000-01-02','address':'123 Nguyễn Trãi','city':'Hồ Chí Minh'})
    assert result.status_code == 200
    profile = result.json()
    assert profile['id'] == owner['id'] and profile['email'] == owner['email'] and profile['role'] == 'customer'
    assert profile['full_name'] == 'Nguyễn An' and profile['phone'] == '+84912345678'
    assert profile['date_of_birth'] == '2000-01-02'
    with session_factory() as db:
        user = db.scalar(select(User).where(User.email==credentials['email']))
        assert user.full_name == 'Nguyễn An' and user.date_of_birth == date(2000,1,2)
        assert db.scalar(select(User).where(User.email=='other-profile@example.com')).full_name is None
        assert db.scalar(select(AuthAudit).where(AuthAudit.event=='PROFILE_UPDATED')) is not None
    assert client.get('/auth/me', headers=headers).json()['address'] == '123 Nguyễn Trãi'
    assert client.patch('/auth/me', headers=headers, json={'city':None,'date_of_birth':None}).json()['full_name'] == 'Nguyễn An'
    assert client.get('/auth/me', headers=headers).json()['city'] is None


@pytest.mark.parametrize('body', [{}, {'role':'admin'}, {'email':'changed@example.com'}, {'is_email_verified':True}, {'id':'someone-else'}, {'full_name':'X'}, {'phone':'not-a-phone'}, {'date_of_birth':'2999-01-01'}, {'date_of_birth':'1800-01-01'}, {'address':'123'}])
def test_profile_rejects_invalid_data_and_identity_changes(body, client, account, session_factory):
    owner, headers = account
    assert client.patch('/auth/me',headers=headers,json=body).status_code == 422
    with session_factory() as db:
        stored = db.scalar(select(User))
        assert stored.email == owner['email'] and stored.role == 'customer' and stored.full_name is None


def test_profile_requires_live_session_and_blocks_spoofed_identity(client, account):
    _, headers = account
    assert client.patch('/auth/me',json={'full_name':'Anonymous'}).status_code == 401
    assert client.post('/auth/logout',headers=headers).status_code == 204
    assert client.patch('/auth/me',headers=headers,json={'full_name':'Revoked session'}).status_code == 401


def test_unknown_or_disabled_email_cannot_get_reset_code_or_create_account(client, credentials, account, session_factory, delivery):
    unknown = 'not-registered@example.com'
    assert client.post('/auth/password/request-code',json={'email':unknown}).status_code == 404
    assert delivery == []
    assert client.post('/auth/password/verify-code',json={'email':unknown,'code':'123456'}).status_code == 400
    with session_factory() as db:
        user = db.scalar(select(User)); user.is_active=False; db.commit()
    assert client.post('/auth/password/request-code',json={'email':credentials['email']}).status_code == 404
    with session_factory() as db:
        assert db.scalar(select(User).where(User.email==unknown)) is None
        assert not list(db.scalars(select(EmailCode)))


def challenge(client, email, delivery):
    sent=client.post('/auth/password/request-code',json={'email':email})
    assert sent.status_code==202
    code=delivery[-1][1]
    verified=client.post('/auth/password/verify-code',json={'email':email,'code':code})
    assert verified.status_code==200
    assert verified.headers['cache-control']=='no-store'
    return code, verified.json()['reset_token']


def test_password_fields_require_verified_code_grant_and_grant_is_one_time(client, credentials, account, session_factory, delivery):
    _, headers = account
    code, token = challenge(client, credentials['email'], delivery)
    with session_factory() as db:
        record=db.get(EmailCode,code_key(credentials['email'],'reset'))
        assert record.code_hash is None and record.reset_token_hash != token and len(record.reset_token_hash)==64
        assert password_hash.verify(credentials['password'],db.scalar(select(User)).password_hash)
    # Verification alone does not change the password or revoke a valid session.
    assert client.get('/auth/me',headers=headers).status_code==200
    assert client.post('/auth/password/verify-code',json={'email':credentials['email'],'code':code}).status_code==400
    assert client.post('/auth/password/reset',json={'email':credentials['email'],'password':'Changed-password-123'}).status_code==422
    assert client.post('/auth/password/reset',json={'email':'other@example.com','reset_token':token,'password':'Changed-password-123'}).status_code==400
    body={'email':credentials['email'],'reset_token':token,'password':'Changed-password-123'}
    assert client.post('/auth/password/reset',json=body).status_code==200
    assert client.post('/auth/password/reset',json=body).status_code==400
    assert client.post('/auth/login',json=credentials).status_code==401
    assert client.get('/auth/me',headers=headers).status_code==401
    assert client.post('/auth/login',json={**credentials,'password':body['password']}).status_code==200


@pytest.mark.parametrize('cause',['expired','new-code'])
def test_expired_or_superseded_reset_grant_cannot_change_password(cause, client, credentials, account, session_factory, delivery):
    _, token = challenge(client,credentials['email'],delivery)
    with session_factory() as db:
        record=db.get(EmailCode,code_key(credentials['email'],'reset'))
        if cause=='expired': record.reset_expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)
        else: record.requested_at=datetime.now(timezone.utc)-timedelta(minutes=2)
        db.commit()
    if cause=='new-code': assert client.post('/auth/password/request-code',json={'email':credentials['email']}).status_code==202
    assert client.post('/auth/password/reset',json={'email':credentials['email'],'reset_token':token,'password':'Changed-password-123'}).status_code==400
    assert client.post('/auth/login',json=credentials).status_code==200


def test_failed_mail_delivery_does_not_advance_reset_flow(client, credentials, account, session_factory, delivery, monkeypatch):
    def unavailable(*args):raise HTTPException(503,'offline')
    monkeypatch.setattr(mail,'send_code',unavailable)
    assert client.post('/auth/password/request-code',json={'email':credentials['email']}).status_code==503
    with session_factory() as db:
        record=db.get(EmailCode,code_key(credentials['email'],'reset'))
        assert record.code_hash is None and record.reset_token_hash is None
