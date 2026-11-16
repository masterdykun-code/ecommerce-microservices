"""Run isolated PostgreSQL coupon contention/report checks using the Compose Order image.

From project root: python backend/testsupport/check_postgres_promotions.py
Requires the updated order-service and order-db to be running.
Creates a uniquely named temporary database and drops only that database.
"""
import json
import subprocess
from uuid import uuid4

CONTAINER_CHECK = r"""
import concurrent.futures
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
import sys
import threading
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.models import Coupon, CouponUsage, Order
from app.coupons import reserve_coupon, settle_coupon
from app.reporting import revenue

database = sys.argv[1]
assert database.startswith('admin_features_test_') and len(database) < 64
url = make_url(os.environ['DATABASE_URL']).set(database=database)
engine = create_engine(url)
factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
Base.metadata.create_all(engine)

def fresh_order(customer):
    return Order(customer_id=customer, idempotency_key=uuid4().hex, status='CHECKOUT_PENDING',
                 total_amount=Decimal('100'), subtotal_amount=Decimal('100'), discount_amount=Decimal('0'), currency='VND')

def race(code, total_limit, customer_limit, same_customer):
    now = datetime.now(timezone.utc)
    with factory() as session:
        coupon = Coupon(code=code, kind='PERCENT', value=Decimal('10'), min_subtotal=Decimal('0'),
                        usage_limit=total_limit, per_customer_limit=customer_limit, is_active=True,
                        starts_at=now - timedelta(days=1), ends_at=now + timedelta(days=1))
        session.add(coupon)
        session.commit()
        coupon_id = coupon.id
    customer = uuid4()
    barrier = threading.Barrier(2)
    def claim(index):
        with factory() as session:
            order = fresh_order(customer if same_customer else uuid4())
            session.add(order)
            session.flush()
            barrier.wait(timeout=10)
            try:
                reserve_coupon(session, order, code)
                session.commit()
                return str(order.id)
            except HTTPException as error:
                session.rollback()
                assert error.status_code == 409
                return None
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(claim, index) for index in range(2)]
        outcomes = [future.result(timeout=25) for future in futures]
    assert sum(result is not None for result in outcomes) == 1, outcomes
    with factory() as session:
        live = session.scalar(select(func.count()).select_from(CouponUsage).where(
            CouponUsage.coupon_id == coupon_id, CouponUsage.status.in_(('RESERVED', 'CONSUMED'))))
        assert live == 1
        winner = session.scalar(select(Order).where(Order.coupon_id == coupon_id))
        assert winner.total_amount == Decimal('90.00')
        settle_coupon(session, winner, 'RELEASED')
        winner.status = 'CANCELLED'
        session.commit()
        next_order = fresh_order(winner.customer_id)
        session.add(next_order)
        session.flush()
        reserve_coupon(session, next_order, code)
        session.commit()
        assert next_order.total_amount == Decimal('90.00')
    print(code + ': two concurrent claims -> one accepted; confirmed release permits reuse.')

try:
    race('RACE-TOTAL', 1, 5, False)
    race('RACE-CUSTOMER', 10, 1, True)
    with factory() as session:
        for timestamp, state, amount, estimated in (
            (datetime(2026, 11, 15, 17, tzinfo=timezone.utc), 'PAID', Decimal('90'), False),
            (datetime(2026, 11, 15, 16, 59, tzinfo=timezone.utc), 'PAID', Decimal('80'), True),
            (datetime(2026, 11, 16, 10, tzinfo=timezone.utc), 'PAYMENT_CONFIRMING', Decimal('90'), False),
        ):
            order = fresh_order(uuid4())
            order.status = state
            order.total_amount = amount
            order.discount_amount = Decimal('100') - amount
            order.payment_id, order.payment_status = uuid4(), 'SUCCEEDED'
            order.paid_at, order.paid_at_estimated = timestamp, estimated
            order.created_at = datetime(2020, 1, 1, tzinfo=timezone.utc)
            session.add(order)
        session.commit()
        daily = revenue(period='day', start_date=date(2026, 11, 16), end_date=date(2026, 11, 16), session=session)
        assert daily['summary']['revenue_amount'] == Decimal('90.00') and daily['summary']['paid_orders'] == 1
        for period in ('day', 'week', 'month', 'year'):
            report = revenue(period=period, start_date=date(2026, 11, 15), end_date=date(2026, 11, 16), session=session)
            assert report['summary']['revenue_amount'] == Decimal('170.00')
            assert report['summary']['paid_orders'] == 2 and report['summary']['estimated_paid_orders'] == 1
    print('PostgreSQL day/week/month/year aggregation, Vietnam midnight and unsettled-payment exclusion: PASS.')
finally:
    engine.dispose()
"""

def run(args, **options):
    return subprocess.run(["docker", "compose", *args], check=True, capture_output=True, **options)


def main():
    configuration = json.loads(run(["config", "--format", "json"], text=True, encoding="utf-8").stdout)
    user = configuration["services"]["order-db"]["environment"]["POSTGRES_USER"]
    database = "admin_features_test_" + uuid4().hex
    created = False
    try:
        run(["exec", "-T", "order-db", "createdb", "-U", user, database])
        created = True
        result = run(["exec", "-T", "order-service", "python", "-", database], input=CONTAINER_CHECK, text=True, encoding="utf-8", timeout=90)
        print(result.stdout)
    except subprocess.CalledProcessError as error:
        print(error.stderr.decode(errors="replace") if isinstance(error.stderr, bytes) else error.stderr)
        raise
    finally:
        if created:
            assert database.startswith("admin_features_test_")
            run(["exec", "-T", "order-db", "dropdb", "-U", user, database])
            print("Temporary PostgreSQL database removed; application databases were not used for test rows.")


if __name__ == "__main__":
    main()
