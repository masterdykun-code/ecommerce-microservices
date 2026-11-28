from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app import mail
from app.models import AuthAudit, PhoneChangeChallenge, User

OLD = '+84901234567'
NEW = '+84912345678'
REQUEST = '/auth/phone/change/request-code'
CONFIRM = '/auth/phone/change/confirm'


@pytest.fixture
def account(client, credentials):
    user = client.post('/auth/register', json=credentials).json()
    token = client.post('/auth/login', json=credentials).json()['access_token']
    return user, {'Authorization': 'Bearer '+token}


@pytest.fixture
def delivery(monkeypatch):
    messages = []
    monkeypatch.setattr(mail, 'send_code', lambda email, code, purpose: messages.append((email, code, purpose)))
    return messages


def first_phone(client, headers, number=OLD):
    result = client.patch('/auth/me', headers=headers, json={'phone':number})
    assert result.status_code == 200, result.text
    return result.json()


def challenge(client, account, delivery, number=NEW):
    _, headers = account
    first_phone(client, headers)
    result = client.post(REQUEST, headers=headers, json={'phone':number})
    assert result.status_code == 202, result.text
    assert result.headers['cache-control'] == 'no-store'
    sent = result.json()
    assert 'code' not in sent and 'delivery_mode' not in sent
    return {'phone':number, 'challenge_id':sent['challenge_id'], 'code':delivery[-1][1]}


def test_first_phone_saves_without_email_and_persists_normalized(client, account, delivery, session_factory):
    user, headers = account
    saved = first_phone(client, headers, '090 123 4567')
    assert saved['phone'] == OLD and 'is_phone_verified' not in saved
    assert delivery == []
    with session_factory() as db:
        assert db.get(User, UUID(user['id'])).phone == OLD
        assert db.scalar(select(PhoneChangeChallenge)) is None
    assert client.patch('/auth/me', headers=headers, json={'phone':'0901234567','city':'Ha Noi'}).status_code == 200


@pytest.mark.parametrize('value', [None, '', '  '])
def test_existing_phone_cannot_be_deleted_and_profile_change_is_atomic(value, client, account, session_factory):
    user, headers = account
    first_phone(client, headers)
    response = client.patch('/auth/me', headers=headers, json={'phone':value,'full_name':'Should not persist'})
    assert response.status_code == 409
    with session_factory() as db:
        stored = db.get(User, UUID(user['id']))
        assert stored.phone == OLD and stored.full_name is None


def test_cannot_replace_phone_by_profile_patch_or_send_code_for_initial_number(client, account, delivery):
    _, headers = account
    assert client.post(REQUEST, headers=headers, json={'phone':NEW}).status_code == 409
    assert delivery == []
    first_phone(client, headers)
    assert client.patch('/auth/me', headers=headers, json={'phone':NEW}).status_code == 409
    assert client.get('/auth/me', headers=headers).json()['phone'] == OLD


def test_email_change_preserves_old_phone_until_confirm_and_consumes_code_once(client, account, delivery, session_factory):
    user, headers = account
    proof = challenge(client, account, delivery)
    assert delivery[-1][0] == user['email'] and delivery[-1][2] == 'phone_change'
    assert client.get('/auth/me', headers=headers).json()['phone'] == OLD
    with session_factory() as db:
        record = db.get(PhoneChangeChallenge, UUID(user['id']))
        assert record.code_hash != proof['code'] and len(record.code_hash) == 64
        assert record.previous_phone == OLD and record.email == user['email']
    result = client.post(CONFIRM, headers=headers, json=proof)
    assert result.status_code == 200 and result.json()['phone'] == NEW
    assert result.headers['cache-control'] == 'no-store'
    assert client.post(CONFIRM, headers=headers, json=proof).status_code == 400
    with session_factory() as db:
        assert db.get(User, UUID(user['id'])).phone == NEW
        assert db.get(PhoneChangeChallenge, UUID(user['id'])).code_hash is None
        assert len(list(db.scalars(select(AuthAudit).where(AuthAudit.event == 'PHONE_CHANGED')))) == 1


def test_five_wrong_codes_lock_challenge_and_never_change_phone(client, account, delivery, session_factory):
    user, headers = account
    proof = challenge(client, account, delivery)
    wrong = {**proof,'code':'000000' if proof['code'] != '000000' else '999999'}
    for _ in range(5):
        assert client.post(CONFIRM, headers=headers, json=wrong).status_code == 400
    assert client.post(CONFIRM, headers=headers, json=proof).status_code == 400
    with session_factory() as db:
        assert db.get(User, UUID(user['id'])).phone == OLD
        assert db.get(PhoneChangeChallenge, UUID(user['id'])).attempts == 5


@pytest.mark.parametrize('cause', ['expired','email-changed','old-phone-changed','wrong-target','wrong-challenge'])
def test_email_proof_is_bound_to_account_email_previous_number_target_and_challenge(cause, client, account, delivery, session_factory):
    user, headers = account
    proof = challenge(client, account, delivery)
    with session_factory() as db:
        record = db.get(PhoneChangeChallenge, UUID(user['id']))
        stored = db.get(User, UUID(user['id']))
        if cause == 'expired': record.expires_at = datetime.now(timezone.utc)-timedelta(seconds=1)
        if cause == 'email-changed': record.email = 'different@example.com'
        if cause == 'old-phone-changed': record.previous_phone = '+84922222222'
        db.commit()
    if cause == 'wrong-target': proof['phone'] = '+84933333333'
    if cause == 'wrong-challenge': proof['challenge_id'] = str(uuid4())
    assert client.post(CONFIRM, headers=headers, json=proof).status_code == 400
    assert client.get('/auth/me', headers=headers).json()['phone'] == OLD


def test_resend_invalidates_previous_code_and_rate_limit_survives_target_changes(client, account, delivery, session_factory):
    user, headers = account
    old = challenge(client, account, delivery)
    result = client.post(REQUEST, headers=headers, json={'phone':'+84922222222'})
    assert result.status_code == 429 and result.headers['retry-after'] == '60'
    assert len(delivery) == 1
    with session_factory() as db:
        record = db.get(PhoneChangeChallenge, UUID(user['id']))
        record.requested_at = datetime.now(timezone.utc)-timedelta(minutes=2)
        db.commit()
    result = client.post(REQUEST, headers=headers, json={'phone':NEW})
    assert result.status_code == 202
    assert client.post(CONFIRM, headers=headers, json=old).status_code == 400
    with session_factory() as db:
        record = db.get(PhoneChangeChallenge, UUID(user['id']))
        record.sent_count = 6
        record.requested_at = datetime.now(timezone.utc)-timedelta(minutes=2)
        db.commit()
    assert client.post(REQUEST, headers=headers, json={'phone':NEW}).status_code == 429


def test_smtp_failure_invalidates_code_and_preserves_old_phone(client, account, delivery, session_factory, monkeypatch):
    user, headers = account
    first_phone(client, headers)
    def unavailable(*args):
        delivery.append(args)
        raise HTTPException(503,'Mail unavailable')
    monkeypatch.setattr(mail, 'send_code', unavailable)
    assert client.post(REQUEST, headers=headers, json={'phone':NEW}).status_code == 503
    with session_factory() as db:
        record = db.get(PhoneChangeChallenge, UUID(user['id']))
        assert record.code_hash is None
        proof = {'phone':NEW,'challenge_id':str(record.request_id),'code':delivery[-1][1]}
    assert client.post(CONFIRM, headers=headers, json=proof).status_code == 400
    assert client.get('/auth/me', headers=headers).json()['phone'] == OLD


def second_account(client, credentials):
    creds = {**credentials,'email':'second@example.com'}
    client.post('/auth/register', json=creds)
    token = client.post('/auth/login', json=creds).json()['access_token']
    return {'Authorization':'Bearer '+token}


def test_unique_phone_cannot_be_claimed_initially_or_by_change_and_old_number_is_released(client, account, credentials, delivery):
    _, headers = account
    proof = challenge(client, account, delivery)
    other = second_account(client, credentials)
    assert client.patch('/auth/me', headers=other, json={'phone':'0901234567'}).status_code == 409
    first_phone(client, other, NEW)
    # The target was available when the code was requested, then taken by another account.
    assert client.post(CONFIRM, headers=headers, json=proof).status_code == 409
    assert client.get('/auth/me', headers=headers).json()['phone'] == OLD
    assert client.post(REQUEST, headers=other, json={'phone':OLD}).status_code == 409
    # Freeing NEW requires email confirmation, then the existing valid proof can finish.
    sent = client.post(REQUEST, headers=other, json={'phone':'+84922222222'}).json()
    other_proof = {'phone':'+84922222222','challenge_id':sent['challenge_id'],'code':delivery[-1][1]}
    assert client.post(CONFIRM, headers=other, json=other_proof).status_code == 200
    assert client.post(CONFIRM, headers=headers, json=proof).status_code == 200
    # Old number can now be assigned by the other account, through email confirmation only.
    assert client.get('/auth/me', headers=other).json()['phone'] == '+84922222222'


def test_cross_user_and_revoked_session_cannot_confirm_or_send(client, account, credentials, delivery):
    _, headers = account
    proof = challenge(client, account, delivery)
    other = second_account(client, credentials)
    assert client.post(CONFIRM, headers=other, json=proof).status_code == 400
    assert client.post(REQUEST, json={'phone':NEW}).status_code == 401
    assert client.post('/auth/logout', headers=headers).status_code == 204
    assert client.post(CONFIRM, headers=headers, json=proof).status_code == 401
    assert client.post(REQUEST, headers=headers, json={'phone':NEW}).status_code == 401


@pytest.mark.parametrize('body', [{'phone':'abc'},{'phone':None},{'phone':NEW,'email':'attacker@example.com'}])
def test_invalid_phone_or_alternate_email_rejected(body, client, account, delivery):
    _, headers = account
    first_phone(client, headers)
    assert client.post(REQUEST, headers=headers, json=body).status_code == 422
    assert delivery == []


@pytest.mark.parametrize('method,path', [('post','/auth/phone/request-code'),('post','/auth/phone/verify'),('get','/auth/phone/test-message')])
def test_removed_sms_endpoints_return_404(method, path, client, account):
    _, headers = account
    assert getattr(client, method)(path, headers=headers).status_code == 404


def test_order_eligibility_checks_saved_contact_without_verification_flag(client, account):
    import os
    user, headers = account
    params = {'customer_id':user['id'],'phone':'0901234567'}
    assert client.get('/internal/auth/phone-eligibility', params=params).status_code == 401
    internal = {'X-Internal-Token':os.environ['INTERNAL_API_TOKEN']}
    assert client.get('/internal/auth/phone-eligibility', params=params, headers=internal).json()['matches_account'] is False
    assert client.get('/internal/auth/phone-eligibility', params={**params,'phone':' '*10}, headers=internal).status_code == 422
    first_phone(client, headers)
    result = client.get('/internal/auth/phone-eligibility', params=params, headers=internal)
    assert result.status_code == 200 and result.json()['matches_account'] is True
    params['phone'] = NEW
    assert client.get('/internal/auth/phone-eligibility', params=params, headers=internal).json()['matches_account'] is False
