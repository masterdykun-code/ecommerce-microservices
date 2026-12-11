from collections import defaultdict
from uuid import UUID

from commerce_security import Principal, require_admin, require_internal_token
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response, status
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import get_session
from app.models import (
    InventoryReservation,
    InventoryReservationItem,
    Product,
    StockAdjustment,
    AdminAudit,
)
from app.schemas import (
    ProductCreate,
    ProductReplace,
    ProductRead,
    ProductUpdate,
    StockReservationCreate,
    StockReservationRead,
    StockReturn,
)


router = APIRouter()


def _product_search_statement(search: str):
    term = f"%{search.strip()}%"
    return select(Product).where(
        Product.is_active.is_(True),
        or_(Product.name.ilike(term), Product.sku.ilike(term), Product.description.ilike(term)),
    )


@router.get("/products/search", response_model=list[ProductRead])
def search_products(
    q: str = Query(min_length=1, max_length=100),
    session: Session = Depends(get_session),
) -> list[Product]:
    if not q.strip():
        raise HTTPException(status_code=422, detail="Search query cannot be blank")
    return list(session.scalars(_product_search_statement(q).order_by(Product.id)))


@router.get("/products", response_model=list[ProductRead])
def list_products(
    search: str | None = Query(default=None, min_length=1, max_length=100),
    category: str | None = Query(default=None, min_length=1, max_length=80),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    session: Session = Depends(get_session),
) -> list[Product]:
    statement = select(Product).where(Product.is_active.is_(True))
    if category is not None:
        statement = statement.where(Product.category == category.strip())
    if search is not None:
        if not search.strip():
            raise HTTPException(status_code=422, detail="Search query cannot be blank")
        statement = statement.where(
            or_(
                Product.name.ilike(f"%{search.strip()}%"),
                Product.description.ilike(f"%{search.strip()}%"),
            )
        )
    statement = statement.order_by(Product.id).offset(offset).limit(limit)
    return list(session.scalars(statement))


@router.get(
    "/products/admin/list", response_model=list[ProductRead], dependencies=[Depends(require_admin)]
)
def admin_products(
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    session: Session = Depends(get_session),
):
    return list(session.scalars(select(Product).order_by(Product.id).offset(offset).limit(limit)))


@router.get("/products/{product_id}", response_model=ProductRead)
def get_product(product_id: int = Path(gt=0), session: Session = Depends(get_session)) -> Product:
    product = session.get(Product, product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


@router.post(
    "/products",
    response_model=ProductRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
)
def create_product(
    payload: ProductCreate,
    session: Session = Depends(get_session),
    actor: Principal = Depends(require_admin),
) -> Product:
    product = Product(**payload.model_dump(exclude_none=True))
    session.add(product)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Mã SKU đã được sử dụng.")
    session.add(
        AdminAudit(
            actor_id=actor.user_id,
            action="PRODUCT_CREATED",
            target_id=str(product.id),
            changed_fields=list(payload.model_fields_set),
        )
    )
    session.commit()
    session.refresh(product)
    return product


def _admin_update(session, product_id, values, expected_version, actor):
    product = session.scalar(
        select(Product)
        .where(Product.id == product_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if product is None:
        raise HTTPException(404, "Product not found")
    if "stock" in values:
        if expected_version != product.stock_version:
            raise HTTPException(
                409, "Tồn kho đã thay đổi. Hãy tải lại sản phẩm trước khi điều chỉnh."
            )
        session.add(
            StockAdjustment(
                product_id=product.id,
                actor_id=actor.user_id,
                before=product.stock,
                after=values["stock"],
            )
        )
        product.stock_version += 1
    session.add(
        AdminAudit(
            actor_id=actor.user_id,
            action="PRODUCT_UPDATED",
            target_id=str(product.id),
            changed_fields=sorted(values),
        )
    )
    for field_name, value in values.items():
        if field_name == "sku" and value is None:
            continue
        setattr(product, field_name, value)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "Mã SKU đã được sử dụng.")
    session.refresh(product)
    return product


@router.put("/products/{product_id}", response_model=ProductRead)
def replace_product(
    payload: ProductReplace,
    product_id: int = Path(gt=0),
    session: Session = Depends(get_session),
    actor: Principal = Depends(require_admin),
):
    return _admin_update(
        session,
        product_id,
        payload.model_dump(exclude={"expected_stock_version"}),
        payload.expected_stock_version,
        actor,
    )


@router.patch("/products/{product_id}", response_model=ProductRead)
def update_product(
    payload: ProductUpdate,
    product_id: int = Path(gt=0),
    session: Session = Depends(get_session),
    actor: Principal = Depends(require_admin),
):
    return _admin_update(
        session,
        product_id,
        payload.model_dump(exclude_unset=True, exclude={"expected_stock_version"}),
        payload.expected_stock_version,
        actor,
    )


@router.patch("/products/{product_id}/stock", response_model=ProductRead)
def set_product_stock(
    payload: ProductUpdate,
    product_id: int = Path(gt=0),
    session: Session = Depends(get_session),
    actor: Principal = Depends(require_admin),
):
    if payload.model_fields_set != {"stock", "expected_stock_version"}:
        raise HTTPException(422, "Only stock and expected_stock_version are accepted")
    return _admin_update(
        session, product_id, {"stock": payload.stock}, payload.expected_stock_version, actor
    )


def _normalize_reservation_items(items) -> list[tuple[int, int]]:
    quantities: dict[int, int] = defaultdict(int)
    for item in items:
        quantities[item.product_id] += item.quantity
    return sorted(quantities.items())


def _reservation_items(session: Session, order_id: UUID) -> list[InventoryReservationItem]:
    return list(
        session.scalars(
            select(InventoryReservationItem)
            .where(InventoryReservationItem.order_id == order_id)
            .order_by(InventoryReservationItem.product_id)
        )
    )


def _reservation_response(session: Session, reservation: InventoryReservation) -> dict:
    items = _reservation_items(session, reservation.order_id)
    return {
        "order_id": reservation.order_id,
        "status": reservation.status,
        "items": [{"product_id": item.product_id, "quantity": item.quantity} for item in items],
        "restocked_items": [
            {"product_id": item.product_id, "quantity": item.restocked_quantity}
            for item in items
            if item.restocked_quantity
        ]
        if reservation.status == "RETURNED"
        else None,
        "created_at": reservation.created_at,
        "updated_at": reservation.updated_at,
    }


def _reservation_matches(
    session: Session,
    reservation: InventoryReservation,
    requested_items: list[tuple[int, int]],
) -> bool:
    existing_items = [
        (item.product_id, item.quantity)
        for item in _reservation_items(session, reservation.order_id)
    ]
    return existing_items == requested_items


@router.post(
    "/internal/stock/reservations",
    response_model=StockReservationRead,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_internal_token)],
)
def reserve_stock(
    payload: StockReservationCreate,
    response: Response,
    session: Session = Depends(get_session),
) -> dict:
    """Reserve all requested items atomically. Keep this route internal-only."""
    requested_items = _normalize_reservation_items(payload.items)
    existing_reservation = session.get(InventoryReservation, payload.order_id)
    if existing_reservation is not None:
        if not _reservation_matches(session, existing_reservation, requested_items):
            raise HTTPException(status_code=409, detail="Order already has a different reservation")
        response.status_code = status.HTTP_200_OK
        return _reservation_response(session, existing_reservation)

    for product_id, quantity in requested_items:
        result = session.execute(
            update(Product)
            .where(Product.id == product_id, Product.stock >= quantity, Product.is_active.is_(True))
            .values(
                stock=Product.stock - quantity,
                stock_version=Product.stock_version + 1,
                updated_at=func.now(),
            )
        )
        if result.rowcount == 0:
            product_exists = (
                session.scalar(select(Product.id).where(Product.id == product_id)) is not None
            )
            session.rollback()

            # A concurrent retry with the same order ID may have committed while
            # this transaction waited for the product row lock.
            concurrent_reservation = session.get(InventoryReservation, payload.order_id)
            if concurrent_reservation is not None:
                if not _reservation_matches(session, concurrent_reservation, requested_items):
                    raise HTTPException(
                        status_code=409,
                        detail="Order already has a different reservation",
                    )
                response.status_code = status.HTTP_200_OK
                return _reservation_response(session, concurrent_reservation)
            if not product_exists:
                raise HTTPException(status_code=404, detail=f"Product {product_id} not found")
            raise HTTPException(
                status_code=409,
                detail=f"Insufficient stock for product {product_id}",
            )

    reservation = InventoryReservation(order_id=payload.order_id, status="RESERVED")
    session.add(reservation)
    session.add_all(
        InventoryReservationItem(
            order_id=payload.order_id,
            product_id=product_id,
            quantity=quantity,
        )
        for product_id, quantity in requested_items
    )
    try:
        session.commit()
    except IntegrityError:
        # If a duplicate request won the unique order_id race, this transaction
        # rolls back its stock updates and returns the already-created record.
        session.rollback()
        concurrent_reservation = session.get(InventoryReservation, payload.order_id)
        if concurrent_reservation is None:
            raise HTTPException(status_code=409, detail="Inventory reservation conflict")
        if not _reservation_matches(session, concurrent_reservation, requested_items):
            raise HTTPException(status_code=409, detail="Order already has a different reservation")
        response.status_code = status.HTTP_200_OK
        return _reservation_response(session, concurrent_reservation)

    session.refresh(reservation)
    return _reservation_response(session, reservation)


@router.post(
    "/internal/stock/reservations/{order_id}/commit",
    response_model=StockReservationRead,
    dependencies=[Depends(require_internal_token)],
)
def commit_stock_reservation(order_id: UUID, session: Session = Depends(get_session)) -> dict:
    reservation = session.scalar(
        select(InventoryReservation)
        .where(InventoryReservation.order_id == order_id)
        .with_for_update()
    )
    if reservation is None:
        raise HTTPException(status_code=404, detail="Inventory reservation not found")
    if reservation.status in ("RELEASED", "RETURNED"):
        raise HTTPException(
            status_code=409, detail="Released or returned inventory cannot be committed"
        )
    if reservation.status == "RESERVED":
        reservation.status = "COMMITTED"
        reservation.updated_at = func.now()
        session.commit()
        session.refresh(reservation)
    return _reservation_response(session, reservation)


@router.post(
    "/internal/stock/reservations/{order_id}/release",
    response_model=StockReservationRead,
    dependencies=[Depends(require_internal_token)],
)
def release_stock_reservation(order_id: UUID, session: Session = Depends(get_session)) -> dict:
    reservation = session.scalar(
        select(InventoryReservation)
        .where(InventoryReservation.order_id == order_id)
        .with_for_update()
    )
    if reservation is None:
        raise HTTPException(status_code=404, detail="Inventory reservation not found")
    if reservation.status in ("COMMITTED", "RETURNED"):
        raise HTTPException(status_code=409, detail="Committed inventory cannot be released")
    if reservation.status == "RELEASED":
        return _reservation_response(session, reservation)

    for item in _reservation_items(session, order_id):
        result = session.execute(
            update(Product)
            .where(Product.id == item.product_id)
            .values(
                stock=Product.stock + item.quantity,
                stock_version=Product.stock_version + 1,
                updated_at=func.now(),
            )
        )
        if result.rowcount == 0:
            session.rollback()
            raise HTTPException(
                status_code=409,
                detail=f"Cannot release reservation: product {item.product_id} is missing",
            )

    reservation.status = "RELEASED"
    reservation.updated_at = func.now()
    session.commit()
    session.refresh(reservation)
    return _reservation_response(session, reservation)


@router.post(
    "/internal/stock/reservations/{order_id}/return",
    response_model=StockReservationRead,
    dependencies=[Depends(require_internal_token)],
)
def return_stock(
    order_id: UUID, payload: StockReturn | None = None, session: Session = Depends(get_session)
):
    receipt = session.scalar(
        select(InventoryReservation)
        .where(InventoryReservation.order_id == order_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not receipt:
        raise HTTPException(404, "Không tìm thấy biên nhận kho.")
    if receipt.status not in ("COMMITTED", "RETURNED"):
        raise HTTPException(409, "Chỉ nhập lại hàng đã chốt cho đơn đã thanh toán.")
    items = _reservation_items(session, order_id)
    ordered = {line.product_id: line.quantity for line in items}
    quantities = {line.product_id: line.quantity for line in payload.items} if payload else ordered
    if (payload and len(quantities) != len(payload.items)) or any(
        quantity > ordered.get(product_id, 0) for product_id, quantity in quantities.items()
    ):
        raise HTTPException(409, "Số lượng nhập lại không khớp với hàng trong đơn.")
    if receipt.status == "RETURNED":
        recorded = {
            line.product_id: line.restocked_quantity for line in items if line.restocked_quantity
        }
        if recorded != quantities:
            raise HTTPException(409, "Đơn đã nhập lại kho với số lượng khác.")
        return _reservation_response(session, receipt)
    for line in items:
        quantity = quantities.get(line.product_id, 0)
        line.restocked_quantity = quantity
        if not quantity:
            continue
        updated = session.execute(
            update(Product)
            .where(Product.id == line.product_id, Product.stock <= 2147483647 - quantity)
            .values(
                stock=Product.stock + quantity,
                stock_version=Product.stock_version + 1,
                updated_at=func.now(),
            )
        )
        if updated.rowcount != 1:
            session.rollback()
            raise HTTPException(409, "Không thể nhập lại tồn kho; cần kiểm tra sản phẩm.")
    receipt.status = "RETURNED"
    session.commit()
    return _reservation_response(session, receipt)


@router.delete(
    "/products/{product_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_admin)],
)
def delete_product(
    product_id: int = Path(gt=0),
    session: Session = Depends(get_session),
    actor: Principal = Depends(require_admin),
) -> Response:
    product = session.scalar(select(Product).where(Product.id == product_id).with_for_update())
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if product.is_active:
        product.is_active = False
        session.add(
            AdminAudit(
                actor_id=actor.user_id,
                action="PRODUCT_ARCHIVED",
                target_id=str(product.id),
                changed_fields=["is_active"],
            )
        )
        session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/health", response_model=None)
def health(session: Session = Depends(get_session)) -> dict[str, str] | Response:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        session.rollback()
        return Response(
            content='{"status":"unhealthy","database":"unavailable"}',
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            media_type="application/json",
        )
    return {"status": "ok", "database": "ok"}
