from datetime import datetime, timedelta, timezone
import os
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
    false,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        UniqueConstraint("customer_id", "idempotency_key", name="uq_orders_customer_key"),
        CheckConstraint(
            "status IN ('CHECKOUT_PENDING', 'PENDING_PAYMENT', 'CHECKOUT_FAILED', "
            "'CANCEL_PENDING', 'CANCELLED', 'PAYMENT_PENDING', 'PAYMENT_CONFIRMING', "
            "'PAYMENT_RELEASING', 'PAID', 'PAYMENT_FAILED')",
            name="ck_orders_status",
        ),
        CheckConstraint("currency = 'VND'", name="ck_orders_currency"),
        CheckConstraint(
            "payment_status IS NULL OR payment_status IN ('SUCCEEDED', 'FAILED')",
            name="ck_orders_payment_status",
        ),
        CheckConstraint(
            "payment_outcome IS NULL OR payment_outcome IN ('success', 'failure')",
            name="ck_orders_payment_outcome",
        ),
        CheckConstraint("total_amount > 0", name="ck_orders_total_positive"),
        CheckConstraint(
            "fulfillment_status IN ('UNFULFILLED', 'PACKING', 'SHIPPED', 'DELIVERED')",
            name="ck_orders_fulfillment",
        ),
        Index("ix_orders_customer_created", "customer_id", "created_at"),
        Index("ix_orders_paid_at", "paid_at"),
        CheckConstraint(
            "cart_cleanup_status IN ('PENDING','APPLIED','NOT_REQUIRED')",
            name="ck_orders_cart_cleanup",
        ),
        CheckConstraint(
            "status <> 'PAID' OR (payment_status IS NOT NULL AND payment_status = 'SUCCEEDED' AND payment_id IS NOT NULL)",
            name="ck_orders_paid_binding",
        ),
        CheckConstraint(
            "status <> 'PAYMENT_FAILED' OR (payment_status IS NOT NULL AND payment_status = 'FAILED' AND payment_id IS NOT NULL)",
            name="ck_orders_failed_binding",
        ),
        CheckConstraint(
            "fulfillment_status = 'UNFULFILLED' OR status = 'PAID'", name="ck_orders_shipping_paid"
        ),
        CheckConstraint(
            "cart_cleanup_status <> 'APPLIED' OR status = 'PAID'", name="ck_orders_cleanup_paid"
        ),
        CheckConstraint("payment_provider IN ('mock','vnpay_sandbox')", name="ck_orders_provider"),
        CheckConstraint(
            "subtotal_amount > 0 AND discount_amount >= 0 AND shipping_fee >= 0 AND total_amount = subtotal_amount - discount_amount + shipping_fee",
            name="ck_orders_amount_breakdown",
        ),
    )

    shipping_fee: Mapped[Decimal] = mapped_column(
        Numeric(26, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    payment_provider: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default=lambda: os.getenv("PAYMENT_PROVIDER", "mock"),
        server_default="mock",
    )
    replaces_order_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=True, index=True
    )
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cart_cleanup_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="PENDING", server_default="PENDING"
    )
    cart_cleanup_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    cart_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    shipping: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    fulfillment_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="UNFULFILLED", server_default="UNFULFILLED"
    )
    tracking_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    courier: Mapped[str | None] = mapped_column(String(100), nullable=True)
    cancellation_reason: Mapped[str | None] = mapped_column(String(30), nullable=True)
    checkout_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=lambda: datetime.now(timezone.utc)
        + timedelta(minutes=int(os.getenv("ORDER_HOLD_MINUTES", "30"))),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    customer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(26, 2), nullable=False)
    subtotal_amount: Mapped[Decimal] = mapped_column(
        Numeric(26, 2),
        nullable=False,
        default=lambda context: Decimal(context.get_current_parameters()["total_amount"])
        + Decimal(context.get_current_parameters().get("discount_amount") or 0),
    )
    discount_amount: Mapped[Decimal] = mapped_column(
        Numeric(26, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    coupon_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("coupons.id"), nullable=True
    )
    coupon_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paid_at_estimated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    currency: Mapped[str] = mapped_column(
        String(3), nullable=False, default="VND", server_default="VND"
    )
    payment_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    payment_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payment_outcome: Mapped[str | None] = mapped_column(String(10), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    @property
    def return_supported(self):
        return self.payment_provider in ("mock", "vnpay_sandbox")

    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", cascade="all, delete-orphan", order_by="OrderItem.product_id"
    )


class OrderItem(Base):
    __tablename__ = "order_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_order_items_quantity_positive"),
        CheckConstraint("unit_price > 0", name="ck_order_items_price_positive"),
    )

    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), primary_key=True
    )
    # References Catalog through HTTP; there is no foreign key across databases.
    product_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    cart_generation: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    cart_added_through: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    order: Mapped[Order] = relationship(back_populates="items")


class Coupon(Base):
    __tablename__ = "coupons"
    __table_args__ = (
        CheckConstraint("kind IN ('PERCENT', 'FIXED')", name="ck_coupons_kind"),
        CheckConstraint(
            "value > 0 AND (kind <> 'PERCENT' OR value < 100)", name="ck_coupons_value"
        ),
        CheckConstraint(
            "min_subtotal >= 0 AND (max_discount IS NULL OR max_discount > 0)",
            name="ck_coupons_amounts",
        ),
        CheckConstraint("usage_limit IS NULL OR usage_limit > 0", name="ck_coupons_usage_limit"),
        CheckConstraint(
            "per_customer_limit > 0 AND ends_at > starts_at", name="ck_coupons_validity"
        ),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    min_subtotal: Mapped[Decimal] = mapped_column(
        Numeric(26, 2), nullable=False, default=Decimal("0")
    )
    max_discount: Mapped[Decimal | None] = mapped_column(Numeric(26, 2), nullable=True)
    usage_limit: Mapped[int | None] = mapped_column(Integer, nullable=True)
    per_customer_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class CouponUsage(Base):
    __tablename__ = "coupon_usages"
    __table_args__ = (
        CheckConstraint(
            "status IN ('RESERVED', 'CONSUMED', 'RELEASED')", name="ck_coupon_usages_status"
        ),
        Index("ix_coupon_usages_customer", "coupon_id", "customer_id", "status"),
    )
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id"), primary_key=True
    )
    coupon_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("coupons.id"), nullable=False
    )
    customer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="RESERVED")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class OrderEvent(Base):
    __tablename__ = "order_events"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False, index=True
    )
    actor_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    previous_state: Mapped[str | None] = mapped_column(String(30), nullable=True)
    new_state: Mapped[str] = mapped_column(String(30), nullable=False)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class AdminAudit(Base):
    __tablename__ = "admin_audit"
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    target_id: Mapped[str] = mapped_column(String(100), nullable=False)
    changed_fields: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    note: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class NotificationOutbox(Base):
    __tablename__ = "notification_outbox"
    __table_args__ = (
        UniqueConstraint("order_id", "kind", name="uq_notification_order_kind"),
        CheckConstraint(
            "status IN ('PENDING','SENDING','SENT','DEAD','HELD')", name="ck_notification_status"
        ),
        CheckConstraint("attempts >= 0", name="ck_notification_attempts"),
        CheckConstraint(
            "kind IN ('ORDER_PLACED','PAYMENT_SUCCEEDED','PAYMENT_FAILED','ORDER_CANCELLED','ORDER_SHIPPED','ORDER_DELIVERED','RETURN_REQUESTED','RETURN_APPROVED','REFUND_SUCCEEDED')",
            name="ck_notification_kind",
        ),
        Index("ix_notification_due", "status", "available_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False
    )
    customer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    kind: Mapped[str] = mapped_column(String(30), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="PENDING")
    recipient: Mapped[str | None] = mapped_column(String(320), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    lease_token: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PaymentReconciliation(Base):
    __tablename__ = "payment_reconciliations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('RUNNING','COMPLETED','PENDING','FAILED')", name="ck_reconciliation_status"
        ),
        Index("ix_reconciliation_order_created", "order_id", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False
    )
    actor_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    note: Mapped[str] = mapped_column(String(300), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="RUNNING")
    error_code: Mapped[str | None] = mapped_column(String(100), nullable=True)
    snapshot: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReturnRequest(Base):
    __tablename__ = "return_requests"
    __table_args__ = (
        CheckConstraint("kind IN ('CANCEL','RETURN')", name="ck_return_kind"),
        CheckConstraint(
            "status IN ('REQUESTED','APPROVED','REJECTED','RETURN_RECEIVED','REFUND_PENDING','REFUNDED','REFUND_FAILED')",
            name="ck_return_status",
        ),
        CheckConstraint("amount > 0", name="ck_return_amount"),
        CheckConstraint("refund_method IN ('MANUAL','PROVIDER')", name="ck_return_refund_method"),
        CheckConstraint(
            "refund_method <> 'MANUAL' OR (status = 'REFUNDED' AND refunded_at IS NOT NULL AND refund_confirmed_by IS NOT NULL)",
            name="ck_return_manual_confirmation",
        ),
        Index("ix_returns_status_created", "status", "created_at"),
    )
    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id"), nullable=False, unique=True
    )
    customer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    photos: Mapped[list["ReturnPhoto"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="ReturnPhoto.position"
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="REQUESTED")
    amount: Mapped[Decimal] = mapped_column(Numeric(26, 2), nullable=False)
    admin_note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reviewed_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    refund_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    refund_method: Mapped[str | None] = mapped_column(String(20), nullable=True)
    refund_confirmed_by: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    refund_reference: Mapped[str | None] = mapped_column(String(120), nullable=True)
    restock_items: Mapped[list[dict] | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    stock_returned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    last_error: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


class ReturnPhoto(Base):
    __tablename__ = "return_photos"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    return_id: Mapped[UUID] = mapped_column(
        ForeignKey("return_requests.id", ondelete="CASCADE"), index=True
    )
    position: Mapped[int] = mapped_column(Integer)
    source_hash: Mapped[str] = mapped_column(String(64))
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
