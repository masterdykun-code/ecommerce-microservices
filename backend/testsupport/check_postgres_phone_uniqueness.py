"""Real PostgreSQL unique-phone contention and safe phone changes in a disposable database."""
from postgres_checks import run_check

SOURCE = r"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import os,sys,threading
from fastapi import HTTPException
from sqlalchemy import create_engine,select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import User,PhoneChallenge,AuthAudit
from app import phone
from app.schemas import PhoneRequest,PhoneVerifyRequest

engine=create_engine(make_url(os.environ['DATABASE_URL']).set(database=sys.argv[1]))
factory=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False)
Base.metadata.create_all(engine)
os.environ['SMS_BACKEND'],os.environ['APP_ENV']='local','development'
old_numbers=['+84911111111','+84922222222']
target='+84999999999'
try:
    user_ids=[];proofs=[]
    with factory() as db:
        for index,old in enumerate(old_numbers):
            user=User(email=f'phone-{index}@example.com',password_hash='not-for-login',role='customer',is_email_verified=True,phone=old,phone_verified_at=datetime.now(timezone.utc),phone_verification_method='local')
            db.add(user);db.commit();user_ids.append(user.id)
            sent=phone.request_phone_code(PhoneRequest(phone=target),user,db)
            code=db.get(PhoneChallenge,user.id).test_code
            proofs.append(PhoneVerifyRequest(phone=target,challenge_id=sent['challenge_id'],code=code))
    barrier=threading.Barrier(2)
    original=phone.ensure_phone_available
    def simultaneous_check(db,user_id,number):
        original(db,user_id,number)
        barrier.wait(timeout=10)
    phone.ensure_phone_available=simultaneous_check
    def verify(index):
        with factory() as db:
            user=db.get(User,user_ids[index])
            try:
                phone.verify_phone(proofs[index],user,db)
                return index,200
            except HTTPException as error:
                assert error.status_code==409
                return index,error.status_code
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(verify,range(2)))
    phone.ensure_phone_available=original
    assert sorted(status for _,status in results)==[200,409]
    winner=next(index for index,status in results if status==200)
    loser=1-winner
    with factory() as db:
        assert db.get(User,user_ids[winner]).phone==target
        assert db.get(User,user_ids[loser]).phone==old_numbers[loser]
        assert len(list(db.scalars(select(User).where(User.phone==target))))==1
        assert len(list(db.scalars(select(AuthAudit).where(AuthAudit.event=='PHONE_VERIFIED'))))==1
        assert db.get(PhoneChallenge,user_ids[loser]).code_hash is not None
        record=db.get(PhoneChallenge,user_ids[winner]);record.requested_at=datetime.now(timezone.utc)-timedelta(minutes=2);db.commit()
        user=db.get(User,user_ids[winner])
        replacement=phone.request_phone_code(PhoneRequest(phone='+84988888888'),user,db)
        code=db.get(PhoneChallenge,user.id).test_code
        proof=PhoneVerifyRequest(phone=replacement['phone'],challenge_id=replacement['challenge_id'],code=code)
        wrong='000000' if code!='000000' else '999999'
        try:phone.verify_phone(proof.model_copy(update={'code':wrong}),user,db);raise AssertionError('Wrong code accepted')
        except HTTPException as error:assert error.status_code==400
        assert db.get(User,user_ids[winner]).phone==target
        changed=phone.verify_phone(proof,user,db)
        assert changed.phone=='+84988888888' and changed.is_phone_verified
    with factory() as db:
        user=db.get(User,user_ids[loser])
        claimed=phone.verify_phone(proofs[loser],user,db)
        assert claimed.phone==target and claimed.is_phone_verified
        assert len(set(db.scalars(select(User.phone))))==2
    print('PASS PostgreSQL: two simultaneous valid OTP claims produce exactly one 200 and one 409; losing account retains its previous verified number and no false audit.')
    print('PASS PostgreSQL: wrong replacement code preserves old phone; correct code atomically changes it and releases the old number for another verified account.')
finally:engine.dispose()
"""
if __name__=='__main__':run_check('auth',SOURCE,fresh_container=True)
