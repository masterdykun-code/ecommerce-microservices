"""Real PostgreSQL one-time reset code contention and session revocation."""
from postgres_checks import run_check
SOURCE = r"""
from concurrent.futures import ThreadPoolExecutor
import os, sys, threading
from fastapi import HTTPException, Response
from sqlalchemy import create_engine, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app import mail
from app.database import Base
from app.models import EmailCode, User
from app.security import password_hash
from app.schemas import Credentials, ProfileUpdate
from app.routers import login, update_profile
from app.recovery import request_code, reset_with_token, verify_reset_code
from app.sessions import inspect_token

engine = create_engine(make_url(os.environ['DATABASE_URL']).set(database=sys.argv[1]))
factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base.metadata.create_all(engine)
os.environ['SMTP_HOST'], os.environ['SMTP_FROM'] = 'smtp.test', 'shop@example.com'
messages=[]
mail.send_code=lambda email,code,purpose: messages.append(code)
email,password='postgres-test@example.com','Initial-password-12345'
try:
    with factory() as db:
        db.add(User(email=email,password_hash=password_hash.hash(password),is_email_verified=True,role='customer')); db.commit()
        old_token=login(Credentials(email=email,password=password),Response(),db)['access_token']
        request_code(db,email,'reset')
    code=messages[-1]
    with factory() as db:
        token=verify_reset_code(db,email,code)['reset_token']
    barrier=threading.Barrier(2)
    def reset(index):
        with factory() as db:
            barrier.wait(timeout=10)
            try:
                reset_with_token(db,email,token,f'New-password-12345-{index}')
                return index,200
            except HTTPException as error:
                return index,error.status_code
    with ThreadPoolExecutor(max_workers=2) as executor:
        results=list(executor.map(reset,range(2)))
    assert sorted(status for _,status in results)==[200,400]
    winner=next(index for index,status in results if status==200)
    with factory() as db:
        user=db.scalar(select(User))
        assert password_hash.verify(f'New-password-12345-{winner}',user.password_hash)
        assert db.scalar(select(EmailCode)).code_hash is None
        try:
            inspect_token(db,old_token)
            raise AssertionError('Old session was accepted')
        except HTTPException as error:
            assert error.status_code==401
        try:
            login(Credentials(email=email,password=password),Response(),db)
            raise AssertionError('Old password was accepted')
        except HTTPException as error:
            assert error.status_code==401
        new_token = login(Credentials(email=email,password=f'New-password-12345-{winner}'),Response(),db)['access_token']
        from commerce_security import Principal
        from fastapi.security import HTTPAuthorizationCredentials
        from datetime import date
        from app.phone import request_phone_code, verify_phone
        from app.models import PhoneChallenge
        from app.schemas import PhoneRequest, PhoneVerifyRequest
        os.environ['SMS_BACKEND'],os.environ['APP_ENV']='local','development'
        sent=request_phone_code(PhoneRequest(phone='0912345678'),user,db)
        code=db.get(PhoneChallenge,user.id).test_code
        user=verify_phone(PhoneVerifyRequest(phone=sent['phone'],challenge_id=sent['challenge_id'],code=code),user,db)
        assert user.is_phone_verified and user.phone_verification_method=='local'
        profile = update_profile(ProfileUpdate(full_name='PostgreSQL Profile',phone='+84 912 345 678',date_of_birth='2000-01-02',address='123 Nguyen Trai',city='Ho Chi Minh'),
            credentials=HTTPAuthorizationCredentials(scheme='Bearer',credentials=new_token),principal=Principal(user.id,'customer'),session=db)
        assert profile.phone == '+84912345678' and profile.date_of_birth == date(2000,1,2)
    with factory() as db:
        stored=db.scalar(select(User))
        assert stored.full_name == 'PostgreSQL Profile' and stored.address == '123 Nguyen Trai'
        assert stored.date_of_birth == date(2000,1,2)
    print('PASS PostgreSQL: personal profile stored and reloaded, normalized phone and date of birth preserved.')
    print('PASS PostgreSQL: reset verified reset grant consumed exactly once under concurrency, actual password hash changed and old session revoked.')
finally:
    engine.dispose()
"""
if __name__ == '__main__':
    run_check('auth', SOURCE)
