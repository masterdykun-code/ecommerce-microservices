"""Exercise phone uniqueness and email change concurrency in disposable PostgreSQL."""
from postgres_checks import run_check

SOURCE = r"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timedelta,timezone
import os,sys,threading
from fastapi import HTTPException,Response
from sqlalchemy import create_engine,select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from app.database import Base
from app.models import User,PhoneChangeChallenge,AuthAudit
from app import phone,mail
from app.schemas import PhoneChangeRequest,PhoneChangeConfirm

engine=create_engine(make_url(os.environ['DATABASE_URL']).set(database=sys.argv[1]))
factory=sessionmaker(bind=engine,autoflush=False,expire_on_commit=False)
Base.metadata.create_all(engine)
messages={}
mail.send_code=lambda email,code,purpose:messages.__setitem__(email,code)
target='+84999999999'
original=phone.ensure_phone_available
try:
    ids=[]
    with factory() as db:
        for index in range(2):
            user=User(email=f'phone-{index}@example.com',password_hash='test-hash',role='customer',is_email_verified=True)
            db.add(user);db.commit();ids.append(user.id)
    barrier=threading.Barrier(2)
    def simultaneous(db,user_id,number):
        original(db,user_id,number)
        barrier.wait(timeout=15)
    phone.ensure_phone_available=simultaneous
    def initial(index):
        with factory() as db:
            user=phone.lock_user(db,ids[index])
            try:
                phone.apply_profile_phone(db,user,target);phone.commit_phone(db)
                return index,200
            except HTTPException as error:
                assert error.status_code==409
                return index,409
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(initial,range(2)))
    phone.ensure_phone_available=original
    assert sorted(status for _,status in results)==[200,409]
    winner=next(index for index,status in results if status==200);loser=1-winner
    with factory() as db:
        assert db.get(User,ids[winner]).phone==target and db.get(User,ids[loser]).phone is None
        user=phone.lock_user(db,ids[loser]);phone.apply_profile_phone(db,user,'+84922222222');phone.commit_phone(db)
    proofs=[]
    replacement='+84988888888'
    for index in range(2):
        with factory() as db:
            user=db.get(User,ids[index])
            sent=phone.request_phone_change(PhoneChangeRequest(phone=replacement),Response(),user,db)
            proofs.append(PhoneChangeConfirm(phone=replacement,challenge_id=sent['challenge_id'],code=messages[user.email]))
    previous=[]
    with factory() as db:previous=[db.get(User,uid).phone for uid in ids]
    barrier=threading.Barrier(2)
    phone.ensure_phone_available=simultaneous
    def confirm(index):
        with factory() as db:
            try:
                phone.confirm_phone_change(proofs[index],Response(),db.get(User,ids[index]),db)
                return index,200
            except HTTPException as error:
                assert error.status_code==409
                return index,409
    with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(confirm,range(2)))
    phone.ensure_phone_available=original
    assert sorted(status for _,status in results)==[200,409]
    changed=next(index for index,status in results if status==200);unchanged=1-changed
    with factory() as db:
        assert db.get(User,ids[changed]).phone==replacement
        assert db.get(User,ids[unchanged]).phone==previous[unchanged]
        assert db.get(PhoneChangeChallenge,ids[unchanged]).code_hash is not None
        assert len(list(db.scalars(select(AuthAudit).where(AuthAudit.event=='PHONE_CHANGED'))))==1
        record=db.get(PhoneChangeChallenge,ids[changed]);record.requested_at=datetime.now(timezone.utc)-timedelta(minutes=2);db.commit()
        user=db.get(User,ids[changed])
        sent=phone.request_phone_change(PhoneChangeRequest(phone='+84977777777'),Response(),user,db)
        proof=PhoneChangeConfirm(phone=sent['phone'],challenge_id=sent['challenge_id'],code=messages[user.email])
        wrong='000000' if proof.code!='000000' else '999999'
        try:phone.confirm_phone_change(proof.model_copy(update={'code':wrong}),Response(),user,db);raise AssertionError('Wrong email code accepted')
        except HTTPException as error:assert error.status_code==400
        assert db.get(User,ids[changed]).phone==replacement
    # The same correct email code submitted concurrently is consumed exactly once.
    gate=threading.Barrier(2)
    def replay(_):
        with factory() as db:
            user=db.get(User,ids[changed]);gate.wait(timeout=15)
            try:phone.confirm_phone_change(proof,Response(),user,db);return 200
            except HTTPException as error:assert error.status_code==400;return 400
    with ThreadPoolExecutor(max_workers=2) as pool:assert sorted(pool.map(replay,range(2)))==[200,400]
    with factory() as db:
        user=db.get(User,ids[unchanged])
        phone.confirm_phone_change(proofs[unchanged],Response(),user,db)
        assert user.phone==replacement
        try:phone.apply_profile_phone(db,user,None);raise AssertionError('Saved phone deleted')
        except HTTPException as error:assert error.status_code==409
        assert len(set(db.scalars(select(User.phone))))==2
    print('PASS PostgreSQL: simultaneous initial claims and email-authorized replacements each produce one success and one conflict; losing account keeps its previous phone.')
    print('PASS PostgreSQL: wrong email code preserves phone, concurrent correct-code replay succeeds exactly once, released number can be reused, deletion rejected.')
finally:
    phone.ensure_phone_available=original
    engine.dispose()
"""
if __name__=='__main__':run_check('auth',SOURCE,fresh_container=True)
