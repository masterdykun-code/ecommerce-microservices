from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app import mail
from app.models import EmailCode, User
from app.recovery import code_key
from app.security import password_hash


@pytest.fixture
def delivery(client, credentials, monkeypatch):
    assert client.post('/auth/register', json=credentials).status_code == 201
    messages = []
    monkeypatch.setenv('SMTP_HOST','smtp.test')
    monkeypatch.setenv('SMTP_FROM','shop@example.com')
    monkeypatch.setattr(mail,'send_code',lambda email,code,purpose:messages.append((email,code,purpose)))
    return messages


def test_success_returns_delivery_context_without_otp_or_smtp_secrets(client, credentials, delivery, session_factory, monkeypatch):
    monkeypatch.setenv('SMTP_HOST','mailpit')
    monkeypatch.setenv('SMTP_PASSWORD','private-test-password')
    response = client.post('/auth/email/request-code',json={'email':credentials['email']})
    assert response.status_code == 202
    assert response.json()['delivery_mode'] == 'local'
    assert response.json()['retry_after'] == 60 and response.json()['expires_in'] == 600
    assert delivery[-1][1] not in response.text and 'private-test-password' not in response.text
    with session_factory() as db:
        record = db.get(EmailCode,code_key(credentials['email'],'verify'))
        assert record.code_hash != delivery[-1][1] and record.code_hash


@pytest.mark.parametrize('purpose,path', [('verify','email'),('reset','password')])
def test_smtp_failure_never_reports_success_and_invalidates_undelivered_code(purpose,path,client,credentials,delivery,session_factory,monkeypatch):
    def unavailable(email,code,kind):
        delivery.append((email,code,kind))
        raise HTTPException(503,'SMTP offline')
    monkeypatch.setattr(mail,'send_code',unavailable)
    response = client.post(f'/auth/{path}/request-code',json={'email':credentials['email']})
    assert response.status_code == 503
    assert response.headers['retry-after'] == '60'
    assert response.headers['x-email-delivery'] == 'email'
    with session_factory() as db:
        record = db.get(EmailCode,code_key(credentials['email'],purpose))
        assert record.code_hash is None and record.sent_count == 1
        user = db.query(User).one()
        assert not user.is_email_verified and password_hash.verify(credentials['password'],user.password_hash)
    endpoint = '/auth/email/verify' if purpose == 'verify' else '/auth/password/verify-code'
    assert client.post(endpoint,json={'email':credentials['email'],'code':delivery[-1][1]}).status_code == 400


def test_resend_returns_actual_remaining_cooldown_and_keeps_the_existing_code(client,credentials,delivery,session_factory):
    client.post('/auth/email/request-code',json={'email':credentials['email']})
    with session_factory() as db:
        record = db.get(EmailCode,code_key(credentials['email'],'verify'))
        record.requested_at = datetime.now(timezone.utc)-timedelta(seconds=45)
        previous_hash = record.code_hash
        db.commit()
    response = client.post('/auth/email/request-code',json={'email':credentials['email']})
    assert response.status_code == 429 and 10 <= int(response.headers['retry-after']) <= 15
    assert len(delivery) == 1
    with session_factory() as db:
        assert db.get(EmailCode,code_key(credentials['email'],'verify')).code_hash == previous_hash


def test_hourly_limit_reports_long_wait_instead_of_one_minute(client,credentials,delivery,session_factory):
    client.post('/auth/email/request-code',json={'email':credentials['email']})
    with session_factory() as db:
        record = db.get(EmailCode,code_key(credentials['email'],'verify'))
        now = datetime.now(timezone.utc)
        record.sent_count = 6;record.window_start = now-timedelta(minutes=10)
        record.requested_at = now-timedelta(minutes=2)
        db.commit()
    response = client.post('/auth/email/request-code',json={'email':credentials['email']})
    assert response.status_code == 429 and 2995 <= int(response.headers['retry-after']) <= 3000
    assert len(delivery) == 1
