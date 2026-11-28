from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from commerce_security import get_customer_id
from sqlalchemy.orm import Session
from uuid import UUID
from app.clients import CommerceClient, DependencyError, get_commerce_client
from app.database import get_session
from app.schemas import CouponCodeRequest
from app.coupons import find_coupon, discount_for
from app.shipping import policy, shipping_fee

router = APIRouter()


@router.get("/orders/shipping-policy")
def shipping_policy():
    return policy()


@router.post("/orders/quote")
def quote(
    payload: CouponCodeRequest,
    customer_id: UUID = Depends(get_customer_id),
    db: Session = Depends(get_session),
    client: CommerceClient = Depends(get_commerce_client),
):
    try:
        cart = client.get_cart(customer_id)
        if not cart.items:
            raise HTTPException(409, "Giỏ hàng đang trống.")
        subtotal = Decimal("0")
        for line in cart.items:
            product = client.get_product(line.product_id)
            if line.quantity > product.stock:
                raise HTTPException(409, "Số lượng vượt quá tồn kho.")
            subtotal += product.price * line.quantity
    except DependencyError as error:
        raise HTTPException(error.status_code, str(error)) from error
    discount = (
        discount_for(db, find_coupon(db, payload.coupon_code), customer_id, subtotal)
        if payload.coupon_code
        else Decimal("0")
    )
    fee = shipping_fee(subtotal - discount)
    return {
        "subtotal_amount": str(subtotal),
        "discount_amount": str(discount),
        "shipping_fee": str(fee),
        "total_amount": str(subtotal - discount + fee),
        "coupon_code": payload.coupon_code,
        "currency": "VND",
        "shipping_policy": {k: str(v) for k, v in policy().items()},
    }
