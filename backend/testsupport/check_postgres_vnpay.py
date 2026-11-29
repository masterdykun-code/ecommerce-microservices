"""Test VNPAY migrations and concurrent notifications in a disposable PostgreSQL DB.

Run from repository root. Never changes live orders, products, carts or payment rows.
"""
import os
from pathlib import Path
import subprocess
import sys


def in_container():
    from concurrent.futures import ThreadPoolExecutor
    from datetime import datetime, timedelta, timezone
    import hashlib
    import hmac
    import json
    import re
    from urllib.parse import urlencode
    from uuid import UUID, uuid4
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    original = make_url(os.environ["DATABASE_URL"])
    name = "vnpay_check_" + uuid4().hex
    assert re.fullmatch(r"vnpay_check_[a-f0-9]{32}", name) and name != original.database
    admin = create_engine(original.set(database="postgres"), isolation_level="AUTOCOMMIT")
    isolated = None
    app_engine = None
    created = False
    try:
        with admin.connect() as connection:
            connection.exec_driver_sql('CREATE DATABASE "' + name + '"')
        created = True
        test_url = original.set(database=name)
        os.environ.update(DATABASE_URL=test_url.render_as_string(hide_password=False),
            PAYMENT_PROVIDER="vnpay_sandbox", APP_ENV="development", VNPAY_TMN_CODE="PGTEST",
            VNPAY_HASH_SECRET="isolated-postgres-test-secret", AUTH_SESSION_CHECK_URL="",
            VNPAY_RETURN_URL="http://localhost:8080/thanh-toan/ket-qua")
        def migrate(target):
            result = subprocess.run([sys.executable,"-m","alembic","upgrade",target],capture_output=True,text=True)
            assert result.returncode == 0, "Isolated migration failed"
        migrate("0001_create_payments")
        isolated = create_engine(test_url)
        legacy_id = uuid4()
        with isolated.begin() as connection:
            connection.execute(text("INSERT INTO payments (id,order_id,customer_id,idempotency_key,amount,currency,status) VALUES (:id,:oid,:cid,:key,10000,'VND','FAILED')"),
                {"id":legacy_id,"oid":uuid4(),"cid":uuid4(),"key":"legacy-"+uuid4().hex})
        migrate("0003_refunds")
        old_session_id = uuid4()
        with isolated.begin() as connection:
            connection.execute(text("INSERT INTO payment_sessions (id,order_id,customer_id,amount,currency,status,client_ip,created_at,expires_at) VALUES (:sid,:oid,:cid,185000,'VND','PENDING','127.0.0.1',:created,:expires)"),
                {"sid":old_session_id,"oid":uuid4(),"cid":uuid4(),"created":datetime.now(timezone.utc)-timedelta(minutes=30),"expires":datetime.now(timezone.utc)-timedelta(minutes=15)})
        os.environ.update(VNPAY_LEGACY_TMN_CODE="PGOLD", VNPAY_LEGACY_HASH_SECRET="old-postgres-test-secret")
        migrate("head")
        with isolated.connect() as connection:
            assert connection.execute(text("SELECT merchant_code,status FROM payment_sessions WHERE id=:sid"),{"sid":old_session_id}).one()==("PGOLD","PENDING")
            assert connection.execute(text("SELECT status,amount FROM payments WHERE id=:id"),{"id":legacy_id}).one() == ("FAILED",10000)
        from fastapi.testclient import TestClient
        from app.main import app
        from app.database import engine as app_engine
        headers={"X-Internal-Token":os.environ["INTERNAL_API_TOKEN"]}
        body={"order_id":str(uuid4()),"customer_id":str(uuid4()),"amount":"185000.00","currency":"VND",
              "expires_at":(datetime.now(timezone.utc)+timedelta(minutes=30)).isoformat(),"client_ip":"127.0.0.1"}
        with TestClient(app) as client:
            def start(_):
                response=client.post("/internal/payments/vnpay/sessions",headers=headers,json=body)
                assert response.status_code==200
                return response.json()
            with ThreadPoolExecutor(max_workers=5) as workers:
                sessions=list(workers.map(start,range(5)))
            assert len({item["id"] for item in sessions})==1
            sid=UUID(sessions[0]["id"])
            params={"vnp_TmnCode":"PGTEST","vnp_TxnRef":sid.hex,"vnp_Amount":"18500000",
                    "vnp_ResponseCode":"00","vnp_TransactionStatus":"00","vnp_TransactionNo":"7654321"}
            params["vnp_SecureHash"]=hmac.new(b"isolated-postgres-test-secret",urlencode(sorted(params.items())).encode(),hashlib.sha512).hexdigest()
            def notify(_):
                response=client.get("/payments/vnpay/ipn",params=params)
                assert response.status_code==200
                return response.json()["RspCode"]
            with ThreadPoolExecutor(max_workers=5) as workers:
                results=list(workers.map(notify,range(5)))
            assert results.count("00")==1 and results.count("02")==4
            with isolated.connect() as connection:
                assert connection.execute(text("SELECT COUNT(*) FROM payment_sessions")).scalar_one()==2
                assert connection.execute(text("SELECT COUNT(*) FROM payments")).scalar_one()==2
                assert connection.execute(text("SELECT status,amount FROM payments WHERE id=:id"),{"id":sid}).one()==("SUCCEEDED",185000)
            old_params={**params,"vnp_TmnCode":"PGTEST","vnp_TxnRef":old_session_id.hex,"vnp_TransactionNo":"7654322"}
            old_params.pop("vnp_SecureHash",None)
            old_params["vnp_SecureHash"]=hmac.new(b"isolated-postgres-test-secret",urlencode(sorted(old_params.items())).encode(),hashlib.sha512).hexdigest()
            assert client.get("/payments/vnpay/ipn",params=old_params).json()["RspCode"]=="01"
            old_params.update(vnp_TmnCode="PGOLD")
            old_params.pop("vnp_SecureHash")
            old_params["vnp_SecureHash"]=hmac.new(b"old-postgres-test-secret",urlencode(sorted(old_params.items())).encode(),hashlib.sha512).hexdigest()
            def late_notify(_):
                return client.get("/payments/vnpay/ipn",params=old_params).json()["RspCode"]
            with ThreadPoolExecutor(max_workers=5) as workers:
                old_results=list(workers.map(late_notify,range(5)))
            assert old_results.count("00")==1 and old_results.count("02")==4
            downgrade=subprocess.run([sys.executable,"-m","alembic","downgrade","0003_refunds"],capture_output=True,text=True)
            assert downgrade.returncode!=0,"Mixed merchant history must block unsafe downgrade"
            with isolated.connect() as connection:
                assert connection.execute(text("SELECT merchant_code,status FROM payment_sessions WHERE id=:id"),{"id":old_session_id}).one()==("PGOLD","SUCCEEDED")
                assert connection.execute(text("SELECT count(*) FROM payments")).scalar_one()==3
        print(json.dumps({"postgresql":"passed","legacy_ledger_preserved":True,"concurrent_session_requests":5,
                          "sessions_created":1,"concurrent_notifications":5,"financial_records_created":1,"merchant_backfill_preserved":True,"old_merchant_late_callback_verified":True,"mixed_merchant_downgrade_blocked":True}))
    finally:
        if app_engine is not None:app_engine.dispose()
        if isolated is not None:isolated.dispose()
        if created:
            assert re.fullmatch(r"vnpay_check_[a-f0-9]{32}",name) and name!=original.database
            with admin.connect() as connection:
                connection.exec_driver_sql('DROP DATABASE "'+name+'" WITH (FORCE)')
        admin.dispose()


def main():
    if os.getenv("VNPAY_CHECK_IN_CONTAINER")=="1":
        try:in_container()
        except Exception as error:
            print("Isolated PostgreSQL check failed: "+type(error).__name__)
            raise SystemExit(1)
    else:
        source=Path(__file__).read_text(encoding="utf-8")
        command=["docker","compose","exec","-T","-e","VNPAY_CHECK_IN_CONTAINER=1","payment-service","python","-"]
        result=subprocess.run(command,input=source.encode("utf-8"),capture_output=True,cwd=Path(__file__).resolve().parents[2])
        sys.stdout.buffer.write(result.stdout)
        if result.returncode:
            print("PostgreSQL check did not pass; private connection diagnostics were withheld.")
        raise SystemExit(result.returncode)


if __name__=="__main__":main()
