from datetime import datetime,timedelta,timezone
from uuid import uuid4
from app.cleanup import cleanup
from app.models import User,AuthSession,EmailCode,AuthAudit


def test_cleanup_is_bounded_dry_run_and_keeps_active_reset_grants(session_factory):
    now=datetime.now(timezone.utc)
    uid=uuid4()
    with session_factory() as db:
        db.add(User(id=uid,email='cleanup@example.test',password_hash='test-only',role='customer'))
        db.commit()
        db.add_all([AuthSession(user_id=uid,expires_at=now-timedelta(days=3)),AuthSession(user_id=uid,expires_at=now+timedelta(hours=1))])
        for key,grant in [('expired',None),('active-grant',now+timedelta(minutes=10))]:
            db.add(EmailCode(key=key,email='cleanup@example.test',purpose='reset',expires_at=now-timedelta(days=3),
                requested_at=now-timedelta(days=3),window_start=now-timedelta(days=3),reset_expires_at=grant,sent_count=1,attempts=0))
        db.add(AuthAudit(user_id=uid,event='KEEP_AUDIT'))
        db.commit()
        result=cleanup(db,now=now)
        assert result['counts']['auth_sessions']==1 and result['counts']['email_codes']==1 and not result['applied']
        assert db.query(AuthSession).count()==2 and db.query(EmailCode).count()==2
        cleanup(db,now=now,apply=True)
        assert db.query(AuthSession).count()==1 and db.query(EmailCode).count()==1
        assert db.query(EmailCode).one().key=='active-grant'
        assert db.query(User).count()==1 and db.query(AuthAudit).count()==1
