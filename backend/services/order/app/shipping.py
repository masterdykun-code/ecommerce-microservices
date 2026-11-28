"""Shipping is calculated by Order and snapshotted with each checkout."""

from decimal import Decimal, InvalidOperation
import os
from fastapi import HTTPException


def policy():
    try:
        fee = Decimal(os.getenv("SHIPPING_FEE", "25000"))
        threshold = Decimal(os.getenv("FREE_SHIPPING_THRESHOLD", "500000"))
        if not fee.is_finite() or not threshold.is_finite() or fee < 0 or threshold < 0:
            raise ValueError()
        if fee != fee.quantize(Decimal("0.01")) or threshold != threshold.quantize(Decimal("0.01")):
            raise ValueError()
        return {"fee": fee, "free_from": threshold, "currency": "VND"}
    except (InvalidOperation, ValueError):
        raise HTTPException(503, "Chưa đọc được chính sách vận chuyển.")


def shipping_fee(goods_total, *, has_address=True):
    if not has_address:
        return Decimal("0")  # Old API fixtures/legacy pickups have no delivery address.
    terms = policy()
    return Decimal("0") if goods_total >= terms["free_from"] else terms["fee"]


def apply_shipping(order):
    goods = order.subtotal_amount - order.discount_amount
    order.shipping_fee = shipping_fee(goods, has_address=bool(order.shipping))
    order.total_amount = goods + order.shipping_fee
    if order.payment_provider == "vnpay_sandbox" and not Decimal(
        "5000"
    ) <= order.total_amount <= Decimal("9999999999.99"):
        raise HTTPException(422, "Tổng thanh toán phải từ 5.000đ và trong hạn mức VNPAY hỗ trợ.")
