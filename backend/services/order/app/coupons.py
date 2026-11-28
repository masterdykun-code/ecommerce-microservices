"""Order-wide promotions; reserve a use in the same transaction as the order."""

from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from commerce_security import get_customer_id, require_admin
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.clients import CommerceClient, DependencyError, get_commerce_client
from app.database import get_session
from app.models import AdminAudit, Coupon, CouponUsage
from app.schemas import (
    CouponCreate,
    CouponCodeRequest,
    CouponPage,
    CouponPreview,
    CouponRead,
    CouponStatusUpdate,
)

router = APIRouter()
LIVE_USAGE = ("RESERVED", "CONSUMED")


def utc(value):
    return (
        value.replace(tzinfo=timezone.utc)
        if value.tzinfo is None
        else value.astimezone(timezone.utc)
    )


def coupon_counts(session, coupon_id):
    return dict(
        session.execute(
            select(CouponUsage.status, func.count())
            .where(CouponUsage.coupon_id == coupon_id)
            .group_by(CouponUsage.status)
        ).all()
    )


def coupon_read(session, coupon):
    counts = coupon_counts(session, coupon.id)
    reserved, consumed = counts.get("RESERVED", 0), counts.get("CONSUMED", 0)
    now = datetime.now(timezone.utc)
    state = "ACTIVE"
    if not coupon.is_active:
        state = "DISABLED"
    elif utc(coupon.starts_at) > now:
        state = "SCHEDULED"
    elif utc(coupon.ends_at) <= now:
        state = "EXPIRED"
    elif coupon.usage_limit is not None and reserved + consumed >= coupon.usage_limit:
        state = "EXHAUSTED"
    values = {
        name: getattr(coupon, name) for name in CouponCreate.model_fields if name != "coupon_code"
    }
    values.update(starts_at=utc(coupon.starts_at), ends_at=utc(coupon.ends_at))
    return CouponRead(
        **values,
        coupon_code=coupon.code,
        id=coupon.id,
        created_at=utc(coupon.created_at),
        updated_at=utc(coupon.updated_at),
        consumed_uses=consumed,
        reserved_uses=reserved,
        remaining_uses=None
        if coupon.usage_limit is None
        else max(0, coupon.usage_limit - reserved - consumed),
        state=state,
    )


def find_coupon(session, code, *, lock=False):
    statement = select(Coupon).where(Coupon.code == code)
    if lock:
        statement = statement.with_for_update().execution_options(populate_existing=True)
    coupon = session.scalar(statement)
    if coupon is None:
        raise HTTPException(409, "Mã giảm giá không tồn tại.")
    return coupon


def discount_for(session, coupon, customer_id, subtotal):
    now = datetime.now(timezone.utc)
    if not coupon.is_active:
        raise HTTPException(409, "Mã giảm giá đã tạm ngưng.")
    if now < utc(coupon.starts_at):
        raise HTTPException(409, "Mã giảm giá chưa đến thời gian sử dụng.")
    if now >= utc(coupon.ends_at):
        raise HTTPException(409, "Mã giảm giá đã hết hạn.")
    if subtotal < coupon.min_subtotal:
        raise HTTPException(409, "Giá trị đơn chưa đạt mức tối thiểu của mã giảm giá.")
    used = session.scalar(
        select(func.count())
        .select_from(CouponUsage)
        .where(
            CouponUsage.coupon_id == coupon.id,
            CouponUsage.status.in_(LIVE_USAGE),
        )
    )
    if coupon.usage_limit is not None and used >= coupon.usage_limit:
        raise HTTPException(409, "Mã giảm giá đã hết lượt sử dụng.")
    customer_uses = session.scalar(
        select(func.count())
        .select_from(CouponUsage)
        .where(
            CouponUsage.coupon_id == coupon.id,
            CouponUsage.customer_id == customer_id,
            CouponUsage.status.in_(LIVE_USAGE),
        )
    )
    if customer_uses >= coupon.per_customer_limit:
        raise HTTPException(409, "Bạn đã dùng hoặc đang giữ đủ lượt cho mã giảm giá này.")
    discount = (
        subtotal * coupon.value / Decimal("100") if coupon.kind == "PERCENT" else coupon.value
    )
    if coupon.max_discount is not None:
        discount = min(discount, coupon.max_discount)
    discount = discount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if discount >= subtotal:
        raise HTTPException(409, "Mã giảm giá này cần đơn có số tiền phải thanh toán lớn hơn 0.")
    return discount


def reserve_coupon(session, order, code):
    if not code:
        return
    # PostgreSQL serializes all claims for this coupon, including per-customer limits.
    coupon = find_coupon(session, code, lock=True)
    discount = discount_for(session, coupon, order.customer_id, order.subtotal_amount)
    order.coupon_id, order.coupon_code = coupon.id, coupon.code
    order.discount_amount = discount
    order.total_amount = order.subtotal_amount - discount
    session.add(
        CouponUsage(
            order_id=order.id, coupon_id=coupon.id, customer_id=order.customer_id, status="RESERVED"
        )
    )


def settle_coupon(session, order, state):
    if order.coupon_id is None:
        return
    usage = session.get(CouponUsage, order.id, with_for_update=True)
    if usage is None:
        raise HTTPException(500, "Coupon usage reservation is missing")
    if usage.status == state:
        return
    if usage.status != "RESERVED":
        raise HTTPException(409, "Coupon usage already settled")
    usage.status = state


@router.post("/orders/coupons/preview", response_model=CouponPreview)
def preview(
    payload: CouponCodeRequest,
    customer_id: UUID = Depends(get_customer_id),
    session: Session = Depends(get_session),
    client: CommerceClient = Depends(get_commerce_client),
):
    if not payload.coupon_code:
        raise HTTPException(422, "Nhập mã giảm giá để kiểm tra.")
    try:
        cart = client.get_cart(customer_id)
        if not cart.items:
            raise HTTPException(409, "Cart is empty")
        subtotal = Decimal("0")
        for line in cart.items:
            product = client.get_product(line.product_id)
            if line.quantity > product.stock:
                raise HTTPException(409, "Insufficient stock")
            subtotal += product.price * line.quantity
    except DependencyError as error:
        raise HTTPException(error.status_code, str(error)) from error
    coupon = find_coupon(session, payload.coupon_code)
    discount = discount_for(session, coupon, customer_id, subtotal)
    return CouponPreview(
        coupon_code=coupon.code,
        subtotal_amount=subtotal,
        discount_amount=discount,
        total_amount=subtotal - discount,
    )


@router.get(
    "/orders/admin/coupons", response_model=CouponPage, dependencies=[Depends(require_admin)]
)
def list_coupons(
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    session: Session = Depends(get_session),
):
    total = session.scalar(select(func.count()).select_from(Coupon))
    items = session.scalars(
        select(Coupon).order_by(Coupon.created_at.desc(), Coupon.id).offset(offset).limit(limit)
    )
    return {
        "items": [coupon_read(session, item) for item in items],
        "total": total,
        "offset": offset,
        "limit": limit,
    }


@router.post(
    "/orders/admin/coupons",
    response_model=CouponRead,
    status_code=201,
    dependencies=[Depends(require_admin)],
)
def create_coupon(
    payload: CouponCreate, session: Session = Depends(get_session), actor=Depends(require_admin)
):
    values = payload.model_dump()
    values["code"] = values.pop("coupon_code")
    coupon = Coupon(**values)
    session.add(coupon)
    try:
        session.flush()
        session.add(
            AdminAudit(
                actor_id=actor.user_id,
                action="COUPON_CREATED",
                target_id=str(coupon.id),
                changed_fields=list(values),
            )
        )
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(409, "Mã giảm giá này đã tồn tại.") from error
    session.refresh(coupon)
    return coupon_read(session, coupon)


def locked_coupon(session, coupon_id):
    coupon = session.scalar(
        select(Coupon)
        .where(Coupon.id == coupon_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if coupon is None:
        raise HTTPException(404, "Coupon not found")
    return coupon


@router.put(
    "/orders/admin/coupons/{coupon_id}",
    response_model=CouponRead,
    dependencies=[Depends(require_admin)],
)
def update_coupon(
    coupon_id: UUID,
    payload: CouponCreate,
    session: Session = Depends(get_session),
    actor=Depends(require_admin),
):
    coupon = locked_coupon(session, coupon_id)
    if payload.kind != coupon.kind:
        raise HTTPException(409, "Loại giảm được giữ cố định; hãy tạo mã mới nếu cần đổi loại.")
    if payload.coupon_code != coupon.code:
        raise HTTPException(409, "Mã đã tạo được giữ cố định để đối chiếu lịch sử.")
    counts = coupon_counts(session, coupon.id)
    if payload.usage_limit is not None and payload.usage_limit < sum(
        counts.get(state, 0) for state in LIVE_USAGE
    ):
        raise HTTPException(409, "Giới hạn mới thấp hơn số lượt đã dùng và đang giữ.")
    session.add(
        AdminAudit(
            actor_id=actor.user_id,
            action="COUPON_UPDATED",
            target_id=str(coupon.id),
            changed_fields=sorted(payload.model_fields_set),
        )
    )
    for field, value in payload.model_dump(exclude={"coupon_code"}).items():
        setattr(coupon, field, value)
    session.commit()
    session.refresh(coupon)
    return coupon_read(session, coupon)


@router.patch(
    "/orders/admin/coupons/{coupon_id}/status",
    response_model=CouponRead,
    dependencies=[Depends(require_admin)],
)
def coupon_status(
    coupon_id: UUID,
    payload: CouponStatusUpdate,
    session: Session = Depends(get_session),
    actor=Depends(require_admin),
):
    coupon = locked_coupon(session, coupon_id)
    session.add(
        AdminAudit(
            actor_id=actor.user_id,
            action="COUPON_STATUS_CHANGED",
            target_id=str(coupon.id),
            changed_fields=["is_active"],
        )
    )
    coupon.is_active = payload.is_active
    session.commit()
    session.refresh(coupon)
    return coupon_read(session, coupon)
