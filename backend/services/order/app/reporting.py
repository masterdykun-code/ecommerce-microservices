"""Paid-order reporting, grouped in the store's Vietnam timezone."""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Literal

from commerce_security import require_admin
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import Integer, func, select
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import Order, ReturnRequest
from app.schemas import RevenueReport

router = APIRouter()
SHOP_TIMEZONE = timezone(timedelta(hours=7))


def floor_period(value, period):
    if period == "week":
        return value - timedelta(days=value.weekday())
    if period == "month":
        return value.replace(day=1)
    if period == "year":
        return value.replace(month=1, day=1)
    return value


def next_period(value, period):
    if period == "month":
        return date(
            value.year + (value.month == 12), 1 if value.month == 12 else value.month + 1, 1
        )
    if period == "year":
        return date(value.year + 1, 1, 1)
    return value + timedelta(days=7 if period == "week" else 1)


def empty_point(value):
    return {
        "period_start": value,
        "subtotal_amount": Decimal("0"),
        "discount_amount": Decimal("0"),
        "revenue_amount": Decimal("0"),
        "paid_orders": 0,
        "estimated_paid_orders": 0,
        "shipping_amount": Decimal("0"),
        "refund_amount": Decimal("0"),
        "net_amount": Decimal("0"),
    }


@router.get(
    "/orders/admin/revenue", response_model=RevenueReport, dependencies=[Depends(require_admin)]
)
def revenue(
    period: Literal["day", "week", "month", "year"] = "day",
    source: Literal["all", "mock", "vnpay_sandbox"] = "all",
    start_date: date | None = None,
    end_date: date | None = None,
    session: Session = Depends(get_session),
):
    today = datetime.now(SHOP_TIMEZONE).date()
    end = end_date or today
    start = start_date or end - timedelta(days=29)
    if start > end or end.year >= 9999 or (end - start).days > 3660:
        raise HTTPException(422, "Chọn khoảng ngày hợp lệ, tối đa 10 năm.")
    start_utc = datetime.combine(start, time.min, SHOP_TIMEZONE).astimezone(timezone.utc)
    end_utc = datetime.combine(end + timedelta(days=1), time.min, SHOP_TIMEZONE).astimezone(
        timezone.utc
    )
    if session.get_bind().dialect.name == "postgresql":
        bucket = func.date_trunc(period, func.timezone("Asia/Ho_Chi_Minh", Order.paid_at))
    else:
        if period == "week":
            bucket = func.date(Order.paid_at, "+7 hours", "-6 days", "weekday 1")
        else:
            bucket = func.strftime(
                {"day": "%Y-%m-%d", "month": "%Y-%m-01", "year": "%Y-01-01"}[period],
                Order.paid_at,
                "+7 hours",
            )
    source_filter = () if source == "all" else (Order.payment_provider == source,)
    paid_filter = (
        *source_filter,
        Order.status == "PAID",
        Order.payment_status == "SUCCEEDED",
        Order.payment_id.is_not(None),
        Order.paid_at >= start_utc,
        Order.paid_at < end_utc,
    )
    grouped = session.execute(
        select(
            bucket,
            func.sum(Order.subtotal_amount),
            func.sum(Order.discount_amount),
            func.sum(Order.total_amount),
            func.count(Order.id),
            func.sum(Order.paid_at_estimated.cast(Integer)),
            func.sum(Order.shipping_fee),
        )
        .where(*paid_filter)
        .group_by(bucket)
        .order_by(bucket)
    ).all()
    totals = {}
    for label, subtotal, discount, amount, count, estimated, shipping in grouped:
        label = label.date() if isinstance(label, datetime) else date.fromisoformat(str(label))
        totals[label] = {
            "period_start": label,
            "subtotal_amount": subtotal,
            "discount_amount": discount,
            "revenue_amount": amount,
            "paid_orders": count,
            "estimated_paid_orders": int(estimated or 0),
            "shipping_amount": shipping or Decimal("0"),
            "refund_amount": Decimal("0"),
            "net_amount": amount,
        }
    if session.get_bind().dialect.name == "postgresql":
        refund_bucket = func.date_trunc(
            period, func.timezone("Asia/Ho_Chi_Minh", ReturnRequest.refunded_at)
        )
    elif period == "week":
        refund_bucket = func.date(ReturnRequest.refunded_at, "+7 hours", "-6 days", "weekday 1")
    else:
        refund_bucket = func.strftime(
            {"day": "%Y-%m-%d", "month": "%Y-%m-01", "year": "%Y-01-01"}[period],
            ReturnRequest.refunded_at,
            "+7 hours",
        )
    refunds = session.execute(
        select(refund_bucket, func.sum(ReturnRequest.amount))
        .join(Order, Order.id == ReturnRequest.order_id)
        .where(
            *source_filter,
            ReturnRequest.status == "REFUNDED",
            ReturnRequest.refunded_at >= start_utc,
            ReturnRequest.refunded_at < end_utc,
        )
        .group_by(refund_bucket)
    ).all()
    for label, amount in refunds:
        label = label.date() if isinstance(label, datetime) else date.fromisoformat(str(label))
        point = totals.setdefault(label, empty_point(label))
        point["refund_amount"] = amount
        point["net_amount"] = point["revenue_amount"] - amount
    points = []
    cursor = floor_period(start, period)
    while cursor <= end:
        points.append(totals.get(cursor, empty_point(cursor)))
        cursor = next_period(cursor, period)
    summary = empty_point(start)
    for point in points:
        for key in (
            "subtotal_amount",
            "discount_amount",
            "revenue_amount",
            "paid_orders",
            "estimated_paid_orders",
            "shipping_amount",
            "refund_amount",
            "net_amount",
        ):
            summary[key] += point[key]
    average = (
        (summary["revenue_amount"] / summary["paid_orders"]).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if summary["paid_orders"]
        else Decimal("0")
    )
    statuses = dict(
        session.execute(
            select(Order.status, func.count())
            .where(
                *source_filter,
                Order.created_at >= start_utc,
                Order.created_at < end_utc,
            )
            .group_by(Order.status)
        ).all()
    )
    recent = list(
        session.scalars(
            select(Order).where(*paid_filter).order_by(Order.paid_at.desc(), Order.id).limit(10)
        )
    )
    return {
        "source": source,
        "period": period,
        "start_date": start,
        "end_date": end,
        "summary": summary,
        "average_order_value": average,
        "points": points,
        "order_counts": statuses,
        "recent_orders": recent,
    }
