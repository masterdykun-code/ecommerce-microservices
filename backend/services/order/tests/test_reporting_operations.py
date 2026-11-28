from datetime import datetime, timezone
from decimal import Decimal
from uuid import uuid4

from app.models import Order, ReturnRequest
from conftest import CUSTOMER
from testsupport.security import authorization

ADMIN = authorization(CUSTOMER, "admin")


def add_paid(db, provider, at, amount, shipping=0):
    row = Order(customer_id=CUSTOMER, idempotency_key=str(uuid4()), status="PAID",
                payment_status="SUCCEEDED", payment_id=uuid4(), payment_provider=provider,
                subtotal_amount=Decimal(amount)-Decimal(shipping), discount_amount=0,
                shipping_fee=shipping, total_amount=amount, paid_at=at, currency="VND")
    db.add(row)
    db.commit()
    return row


def test_report_separates_sources_and_dates_refunds_by_refund_time(client, session_factory):
    with session_factory() as db:
        mock = add_paid(db, "mock", datetime(2026,11,20,1,tzinfo=timezone.utc),250000,25000)
        gateway = add_paid(db, "vnpay_sandbox", datetime(2026,11,20,2,tzinfo=timezone.utc),600000)
        db.add(ReturnRequest(order_id=gateway.id, customer_id=CUSTOMER, kind="RETURN",
            reason="Returned delivered goods",status="REFUNDED",amount=gateway.total_amount,
            refunded_at=datetime(2026,11,20,17,tzinfo=timezone.utc),stock_returned=True))
        db.commit()
    def report(source, day):
        response=client.get("/orders/admin/revenue", headers=ADMIN,
            params={"source":source,"start_date":day,"end_date":day})
        assert response.status_code==200,response.text
        return response.json()["summary"]
    all_sales=report("all","2026-11-20")
    assert all_sales["revenue_amount"]=="850000.00" and all_sales["shipping_amount"]=="25000.00"
    assert report("mock","2026-11-20")["revenue_amount"]=="250000.00"
    refund_day=report("vnpay_sandbox","2026-11-21")
    assert refund_day["revenue_amount"]=="0" and refund_day["refund_amount"]=="600000.00"
    assert refund_day["net_amount"]=="-600000.00" and refund_day["paid_orders"]==0
    assert report("mock","2026-11-21")["refund_amount"]=="0"


def test_pending_refunds_do_not_reduce_revenue(client, session_factory):
    with session_factory() as db:
        order=add_paid(db,"vnpay_sandbox",datetime(2026,11,20,2,tzinfo=timezone.utc),250000,25000)
        db.add(ReturnRequest(order_id=order.id,customer_id=CUSTOMER,kind="CANCEL",
            reason="Awaiting provider confirmation",status="REFUND_PENDING",amount=order.total_amount))
        db.commit()
    response=client.get("/orders/admin/revenue?source=vnpay_sandbox&start_date=2026-11-20&end_date=2026-11-20",headers=ADMIN)
    result=response.json()["summary"]
    assert result["revenue_amount"]==result["net_amount"]=="250000.00"
    assert result["refund_amount"]=="0"
