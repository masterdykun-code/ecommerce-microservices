import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from commerce_security import Principal, bearer, get_principal, require_internal_token, unauthorized
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import sms
from app.database import get_session
from app.models import AuthAudit, PhoneChallenge, User
from app.phone_numbers import normalize_phone
from app.recovery import digest, utc
from app.schemas import PhoneRequest, PhoneVerifyRequest, UserRead
from app.sessions import inspect_token

router=APIRouter()


def active_user(credentials=Depends(bearer),principal: Principal=Depends(get_principal),session: Session=Depends(get_session)):
    inspect_token(session,credentials.credentials)
    user=session.get(User,principal.user_id)
    if user is None or not user.is_active:raise unauthorized()
    return user


def code_digest(user_id,phone,code):
    return digest(str(user_id),'phone:'+phone,code)


def phone_in_use():
    return HTTPException(409, "Số điện thoại này đã được sử dụng bởi tài khoản khác. Vui lòng chọn số khác.")


def ensure_phone_available(session, user_id, phone):
    owner = session.scalar(select(User.id).where(User.phone == phone, User.id != user_id).limit(1))
    if owner is not None:
        raise phone_in_use()


def is_phone_conflict(error):
    constraint = getattr(getattr(error.orig, "diag", None), "constraint_name", None)
    return constraint == "uq_users_phone" or "UNIQUE constraint failed: users.phone" in str(error.orig)


@router.post('/auth/phone/request-code',status_code=202)
def request_phone_code(payload: PhoneRequest,user: User=Depends(active_user),session: Session=Depends(get_session)):
    mode=sms.backend()
    if user.is_phone_verified and normalize_phone(user.phone)==payload.phone:
        raise HTTPException(409,"Số điện thoại này đã được xác nhận.")
    ensure_phone_available(session, user.id, payload.phone)
    now=datetime.now(timezone.utc)
    record=session.scalar(select(PhoneChallenge).where(PhoneChallenge.user_id==user.id).with_for_update())
    if record is None:
        record=PhoneChallenge(user_id=user.id,request_id=uuid4(),phone=payload.phone,provider=mode,expires_at=now,requested_at=now-timedelta(minutes=2),window_start=now,sent_count=0,attempts=0)
        session.add(record)
        try:session.flush()
        except IntegrityError:
            session.rollback();raise HTTPException(429,"Vui lòng chờ một phút trước khi gửi lại mã SMS.")
    if utc(record.requested_at)+timedelta(seconds=60)>now:
        raise HTTPException(429,"Vui lòng chờ một phút trước khi gửi lại mã SMS.",headers={"Retry-After":"60"})
    if utc(record.window_start)+timedelta(hours=1)<=now:record.window_start,record.sent_count=now,0
    if record.sent_count>=6:raise HTTPException(429,"Đã đạt giới hạn gửi mã SMS. Vui lòng thử lại sau.")
    code=f'{secrets.randbelow(1000000):06d}'
    record.request_id,record.phone,record.provider=uuid4(),payload.phone,mode
    record.reference=None
    record.code_hash=code_digest(user.id,payload.phone,code) if mode=='local' else None
    record.test_code=code if mode=='local' else None
    record.expires_at,record.requested_at=now+timedelta(minutes=10),now
    record.sent_count+=1;record.attempts=0
    session.commit()
    if mode=='twilio':
        try:record.reference=sms.send(payload.phone)
        except HTTPException:
            record.expires_at=now;session.commit();raise
        session.commit()
    return {"challenge_id":record.request_id,"phone":record.phone,"delivery_mode":'local' if mode=='local' else 'sms',"expires_in":600,"retry_after":60,
        "message":"Đã tạo tin nhắn thử nghiệm. Chưa gửi SMS đến điện thoại thật." if mode=='local' else "Đã gửi mã xác nhận đến số điện thoại của bạn."}


@router.get('/auth/phone/test-message')
def local_message(response: Response,user: User=Depends(active_user),session: Session=Depends(get_session)):
    if os.getenv('SMS_BACKEND')!='local' or os.getenv('APP_ENV','development')=='production':
        raise HTTPException(404,"Not found")
    record=session.get(PhoneChallenge,user.id)
    if record is None or record.provider!='local' or not record.test_code or utc(record.expires_at)<=datetime.now(timezone.utc):
        raise HTTPException(404,"Không có tin nhắn thử nghiệm còn hiệu lực.")
    response.headers['Cache-Control']='no-store'
    response.headers['Pragma']='no-cache'
    return {"challenge_id":record.request_id,"phone":record.phone,"code":record.test_code,"expires_at":utc(record.expires_at),"test_only":True}


@router.post('/auth/phone/verify',response_model=UserRead)
def verify_phone(payload: PhoneVerifyRequest,user: User=Depends(active_user),session: Session=Depends(get_session)):
    mode=sms.backend()
    record=session.scalar(select(PhoneChallenge).where(PhoneChallenge.user_id==user.id).with_for_update())
    if record is None or record.request_id!=payload.challenge_id or record.phone!=payload.phone or record.provider!=mode or record.attempts>=5 or utc(record.expires_at)<=datetime.now(timezone.utc):
        raise HTTPException(400,"Mã SMS không hợp lệ hoặc đã hết hạn.")
    if mode=='local':valid=record.code_hash is not None and hmac.compare_digest(record.code_hash,code_digest(user.id,payload.phone,payload.code))
    elif not record.reference:raise HTTPException(503,"Yêu cầu gửi SMS chưa được xác nhận. Vui lòng thử lại.")
    else:
        try:valid=sms.check(record.phone,record.reference,payload.code)
        except HTTPException as error:
            if error.status_code!=400:raise
            valid=False
    if not valid:
        record.attempts+=1
        if record.attempts>=5:record.code_hash,record.test_code,record.reference=None,None,None;record.expires_at=datetime.now(timezone.utc)
        session.commit()
        raise HTTPException(400,"Mã SMS không hợp lệ hoặc đã hết hạn.")
    user=session.scalar(select(User).where(User.id==user.id).with_for_update().execution_options(populate_existing=True))
    if not user.is_active:raise unauthorized()
    ensure_phone_available(session, user.id, record.phone)
    user.phone=record.phone
    user.phone_verified_at=datetime.now(timezone.utc)
    user.phone_verification_method=record.provider
    record.code_hash,record.test_code,record.reference=None,None,None
    record.expires_at=datetime.now(timezone.utc)
    session.add(AuthAudit(user_id=user.id,event='PHONE_VERIFIED'))
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if is_phone_conflict(error):
            raise phone_in_use() from error
        raise
    session.refresh(user)
    return user


@router.get('/internal/auth/phone-eligibility',dependencies=[Depends(require_internal_token)],include_in_schema=False)
def phone_eligibility(customer_id: UUID,phone: str=Query(min_length=9,max_length=30),session: Session=Depends(get_session)):
    try:canonical=normalize_phone(phone)
    except ValueError:raise HTTPException(422,"Số điện thoại không hợp lệ.")
    user=session.get(User,customer_id)
    eligible=bool(user and user.is_active and user.is_phone_verified and normalize_phone(user.phone)==canonical)
    return {"customer_id":customer_id,"phone":canonical,"verified":eligible}
