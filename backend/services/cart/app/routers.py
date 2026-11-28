from uuid import UUID

from commerce_security import get_customer_id as _get_customer_id, require_internal_token
from fastapi import APIRouter, Depends, HTTPException, Path, Response, status
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.catalog import CatalogClient, get_catalog_client
from app.database import get_session
from app.models import CartItem
from app.schemas import CartItemRead, CartItemSet, CartRead, InternalCartRead


router = APIRouter()


@router.get("/cart", response_model=CartRead)
def get_cart(
    customer_id: UUID = Depends(_get_customer_id),
    session: Session = Depends(get_session),
) -> dict:
    items = list(
        session.scalars(
            select(CartItem)
            .where(CartItem.customer_id == customer_id)
            .order_by(CartItem.product_id)
        )
    )
    return {"customer_id": customer_id, "items": items}


@router.get(
    "/internal/carts/{customer_id}",
    response_model=InternalCartRead,
    dependencies=[Depends(require_internal_token)],
)
def get_internal_cart(customer_id: UUID, session: Session = Depends(get_session)) -> dict:
    """Order supplies the customer ID it already verified from its bearer token."""
    return get_cart(customer_id=customer_id, session=session)


@router.put("/cart/items/{product_id}", response_model=CartItemRead)
def set_cart_item(
    payload: CartItemSet,
    product_id: int = Path(gt=0),
    customer_id: UUID = Depends(_get_customer_id),
    session: Session = Depends(get_session),
    catalog: CatalogClient = Depends(get_catalog_client),
) -> CartItem:
    """Set an absolute quantity; retrying the same request is safe."""
    product = catalog.get_product(product_id)
    if payload.quantity > product.stock:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Requested quantity exceeds available stock ({product.stock})",
        )

    item = session.scalar(
        select(CartItem)
        .where(CartItem.customer_id == customer_id, CartItem.product_id == product_id)
        .with_for_update()
    )
    if item is None:
        item = CartItem(
            customer_id=customer_id,
            product_id=product_id,
            quantity=payload.quantity,
        )
        session.add(item)
    else:
        difference = payload.quantity - item.quantity
        item.added_total += max(0, difference)
        item.removed_total += max(0, -difference)
        item.quantity = payload.quantity

    try:
        session.commit()
    except IntegrityError as exc:
        # A simultaneous first write may have inserted the same composite key.
        # The client can safely retry because this endpoint sets an absolute value.
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cart item changed concurrently; retry the request",
        ) from exc
    session.refresh(item)
    return item


@router.delete("/cart/items/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_cart_item(
    product_id: int = Path(gt=0),
    customer_id: UUID = Depends(_get_customer_id),
    session: Session = Depends(get_session),
) -> Response:
    item = session.get(CartItem, (customer_id, product_id))
    if item is None:
        raise HTTPException(status_code=404, detail="Cart item not found")
    session.delete(item)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/cart", status_code=status.HTTP_204_NO_CONTENT)
def clear_cart(
    customer_id: UUID = Depends(_get_customer_id),
    session: Session = Depends(get_session),
) -> Response:
    session.query(CartItem).filter(CartItem.customer_id == customer_id).delete(
        synchronize_session=False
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
