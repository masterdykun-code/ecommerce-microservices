from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from sqlalchemy import select

from app.models import PhoneChallenge, User
from app import sms


@pytest.fixture
def account(client, credentials):
    user = client.post('/auth/register', json=credentials).json()
    token = client.post('/auth/login', json=credentials).json()['access_token']
    return user, {'Authorization': 'Bearer '+token}


def request_code(client, headers, phone='0901234567'):
    response=client.post('/auth/phone/request-code',headers=headers,json={'phone':phone})
    assert response.status_code==202, response.text
    assert 'code' not in response.json()
    message=client.get('/auth/phone/test-message',headers=headers)
    assert message.status_code==200 and message.headers['cache-control']=='no-store'
    return {**response.json(),'code':message.json()['code']}


def verify(client, headers, challenge, **overrides):
    payload={key:challenge[key] for key in ('phone','challenge_id','code')}
    return client.post('/auth/phone/verify',headers=headers,json={**payload,**overrides})


def test_local_otp_persists_verified_canonical_phone_and_rejects_replay(client, account, session_factory):
    user,headers=account
    sent=request_code(client,headers)
    assert sent['phone']=='+84901234567' and sent['delivery_mode']=='local'
    assert not client.get('/auth/me',headers=headers).json()['is_phone_verified']
    with session_factory() as db:
        row=db.get(PhoneChallenge,UUID(user['id']))
        assert row.code_hash!=sent['code'] and len(row.code_hash)==64
        assert db.get(User,UUID(user['id'])).phone is None
    result=verify(client,headers,sent)
    assert result.status_code==200 and result.json()['is_phone_verified'] is True
    assert result.json()['phone']==sent['phone'] and result.json()['phone_verification_method']=='local'
    assert verify(client,headers,sent).status_code==400
    assert client.get('/auth/phone/test-message',headers=headers).status_code==404
    assert client.post('/auth/phone/request-code',headers=headers,json={'phone':sent['phone']}).status_code==409
    with session_factory() as db:
        assert db.get(User,UUID(user['id'])).phone_verified_at is not None
        assert db.get(PhoneChallenge,UUID(user['id'])).test_code is None


def test_otp_is_bound_to_owner_phone_and_challenge(client, credentials, account):
    _,headers=account
    sent=request_code(client,headers)
    other={**credentials,'email':'other-phone@example.com'}
    client.post('/auth/register',json=other)
    other_headers={'Authorization':'Bearer '+client.post('/auth/login',json=other).json()['access_token']}
    assert client.get('/auth/phone/test-message',headers=other_headers).status_code==404
    assert verify(client,other_headers,sent).status_code==400
    assert verify(client,headers,sent,phone='0912345678').status_code==400
    assert client.post('/auth/phone/request-code',json={'phone':'0901234567'}).status_code==401
    assert client.get('/auth/phone/test-message').status_code==401
    assert verify(client,headers,sent).status_code==200


def test_attempt_limit_and_resend_cooldown(client, account, session_factory):
    user,headers=account;sent=request_code(client,headers)
    assert client.post('/auth/phone/request-code',headers=headers,json={'phone':'0912345678'}).status_code==429
    wrong='000000' if sent['code']!='000000' else '999999'
    for _ in range(5):assert verify(client,headers,sent,code=wrong).status_code==400
    assert verify(client,headers,sent).status_code==400
    with session_factory() as db:
        row=db.get(PhoneChallenge,UUID(user['id']))
        assert row.attempts==5 and row.code_hash is None and row.test_code is None
    assert not client.get('/auth/me',headers=headers).json()['is_phone_verified']


def test_expired_or_superseded_code_cannot_verify(client, account, session_factory):
    user,headers=account;sent=request_code(client,headers)
    with session_factory() as db:
        row=db.get(PhoneChallenge,UUID(user['id']))
        row.expires_at=datetime.now(timezone.utc)-timedelta(seconds=1)
        row.requested_at=datetime.now(timezone.utc)-timedelta(minutes=2);db.commit()
    assert verify(client,headers,sent).status_code==400
    replacement=request_code(client,headers,'0912345678')
    assert verify(client,headers,sent).status_code==400
    assert verify(client,headers,replacement).status_code==200


def test_profile_cannot_bypass_verification_and_clear_removes_proof(client, account):
    _,headers=account
    assert client.patch('/auth/me',headers=headers,json={'phone':'0901234567'}).status_code==409
    sent=request_code(client,headers);assert verify(client,headers,sent).status_code==200
    assert client.patch('/auth/me',headers=headers,json={'phone':'0912345678'}).status_code==409
    assert client.patch('/auth/me',headers=headers,json={'phone':'0901234567'}).status_code==200
    cleared=client.patch('/auth/me',headers=headers,json={'phone':None}).json()
    assert cleared['phone'] is None and cleared['phone_verified_at'] is None and not cleared['is_phone_verified']


def test_internal_eligibility_and_production_reject_local_proof(client, account, monkeypatch):
    user,headers=account;sent=request_code(client,headers);verify(client,headers,sent)
    params={'customer_id':user['id'],'phone':'0901234567'}
    internal={'X-Internal-Token':'test-internal-token'}
    assert client.get('/internal/auth/phone-eligibility',params=params).status_code==401
    assert client.get('/internal/auth/phone-eligibility',headers=internal,params=params).json()['verified'] is True
    assert client.get('/internal/auth/phone-eligibility',headers=internal,params={**params,'phone':'0912345678'}).json()['verified'] is False
    monkeypatch.setenv('APP_ENV','production')
    assert not client.get('/auth/me',headers=headers).json()['is_phone_verified']
    assert not client.get('/internal/auth/phone-eligibility',headers=internal,params=params).json()['verified']
    assert client.get('/auth/phone/test-message',headers=headers).status_code==404
    assert client.post('/auth/phone/request-code',headers=headers,json={'phone':'0912345678'}).status_code==503


@pytest.mark.parametrize('status,phone,reference,expected',[
    ('pending','+84901234567','VE'+'a'*32,False),
    ('approved','+84901234567','VE'+'a'*32,True),
    ('approved','+84912345678','VE'+'a'*32,False),
    ('approved','+84901234567','VE'+'b'*32,False),
])
def test_provider_http_200_requires_approved_matching_identity(monkeypatch,status,phone,reference,expected):
    monkeypatch.setattr(sms,'call',lambda resource,data:{'status':status,'to':phone,'sid':reference})
    assert sms.check('+84901234567','VE'+'a'*32,'123456') is expected


@pytest.mark.parametrize('body',[{'phone':None},{'phone':123456789},{'phone':'not-a-number'},{'phone':True}])
def test_phone_input_validation(body,client,account):
    _,headers=account
    assert client.post('/auth/phone/request-code',headers=headers,json=body).status_code==422


def test_sms_hourly_limit_persists_across_challenges(client,account,session_factory):
    user,headers=account;request_code(client,headers)
    with session_factory() as db:
        record=db.get(PhoneChallenge,UUID(user['id']))
        record.requested_at=datetime.now(timezone.utc)-timedelta(minutes=2)
        record.sent_count=6;db.commit()
    assert client.post('/auth/phone/request-code',headers=headers,json={'phone':'0912345678'}).status_code==429


def test_provider_rejects_nonobject_http_200_without_verifying(monkeypatch):
    from fastapi import HTTPException
    monkeypatch.setattr(sms,'settings',lambda:('AC'+'a'*32,'test-only-token','VA'+'a'*32))
    class Reply:
        status_code=200
        def json(self):return []
    monkeypatch.setattr(sms.requests,'post',lambda *args,**kwargs:Reply())
    with pytest.raises(HTTPException) as error:sms.check('+84901234567','VE'+'a'*32,'123456')
    assert error.value.status_code==502


def another_account(client, credentials):
    details={**credentials,'email':'second-phone@example.com'}
    user=client.post('/auth/register',json=details).json()
    token=client.post('/auth/login',json=details).json()['access_token']
    return user,{'Authorization':'Bearer '+token}


@pytest.mark.parametrize('phone',['0901234567','+84901234567','+84 901 234 567','0084901234567'])
def test_phone_already_owned_is_rejected_before_creating_challenge(phone,client,credentials,account,session_factory):
    _,owner_headers=account
    sent=request_code(client,owner_headers);assert verify(client,owner_headers,sent).status_code==200
    other,headers=another_account(client,credentials)
    result=client.post('/auth/phone/request-code',headers=headers,json={'phone':phone})
    assert result.status_code==409 and 'tài khoản khác' in result.json()['detail']
    assert client.get('/auth/me',headers=headers).json()['phone'] is None
    with session_factory() as db:assert db.get(PhoneChallenge,UUID(other['id'])) is None


def test_claimed_after_code_was_sent_cannot_be_taken_on_verify(client,credentials,account,session_factory):
    _,first_headers=account
    other,other_headers=another_account(client,credentials)
    first=request_code(client,first_headers)
    second=request_code(client,other_headers)
    assert verify(client,first_headers,first).status_code==200
    result=verify(client,other_headers,second)
    assert result.status_code==409
    with session_factory() as db:
        assert db.get(User,UUID(other['id'])).phone is None
        assert db.get(PhoneChallenge,UUID(other['id'])).code_hash is not None


def test_phone_changes_only_after_valid_new_code_and_old_number_becomes_available(client,credentials,account,session_factory):
    owner,headers=account
    initial=request_code(client,headers)
    assert verify(client,headers,initial).status_code==200
    with session_factory() as db:
        row=db.get(PhoneChallenge,UUID(owner['id']))
        row.requested_at=datetime.now(timezone.utc)-timedelta(minutes=2);db.commit()
    new=request_code(client,headers,'0912345678')
    before=client.get('/auth/me',headers=headers).json()
    assert before['phone']==initial['phone'] and before['is_phone_verified']
    wrong='000000' if new['code']!='000000' else '999999'
    assert verify(client,headers,new,code=wrong).status_code==400
    assert client.get('/auth/me',headers=headers).json()['phone']==initial['phone']
    changed=verify(client,headers,new)
    assert changed.status_code==200 and changed.json()['phone']=='+84912345678'
    assert changed.json()['is_phone_verified']
    _,other_headers=another_account(client,credentials)
    released=request_code(client,other_headers,initial['phone'])
    assert verify(client,other_headers,released).status_code==200
    assert client.patch('/auth/me',headers=headers,json={'phone':initial['phone']}).status_code==409
    assert client.get('/auth/me',headers=headers).json()['phone']==new['phone']


def test_database_rejects_duplicate_phone_but_allows_multiple_missing_phones(client,credentials,account,session_factory):
    from sqlalchemy.exc import IntegrityError
    owner,_=account;other,_=another_account(client,credentials)
    with session_factory() as db:
        first=db.get(User,UUID(owner['id']));second=db.get(User,UUID(other['id']))
        assert first.phone is None and second.phone is None
        first.phone='+84901234567';db.commit()
        second.phone=first.phone
        with pytest.raises(IntegrityError):db.commit()
        db.rollback()
        assert db.get(User,UUID(other['id'])).phone is None
