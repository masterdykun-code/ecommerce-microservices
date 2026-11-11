from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from commerce_security import Principal, get_principal
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.clients import PurchaseClient, get_purchase_client
from app.database import get_session
from app.models import Review
from app.schemas import ReviewCreate, ReviewRead, ReviewSummary, ReviewUpdate


router = APIRouter()


@router.get("/reviews", response_model=list[ReviewRead])
def list_reviews(
    product_id: int = Query(gt=0, le=2147483647),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
) -> list[Review]:
    return list(session.scalars(
        select(Review).where(Review.product_id == product_id)
        .order_by(Review.created_at.desc(), Review.id).offset(offset).limit(limit)
    ))


@router.get("/reviews/summary", response_model=ReviewSummary)
def review_summary(
    product_id: int = Query(gt=0, le=2147483647), session: Session = Depends(get_session)
) -> dict:
    count, total = session.execute(select(func.count(Review.id), func.sum(Review.rating)).where(
        Review.product_id == product_id
    )).one()
    average = (Decimal(total) / Decimal(count)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if count else None
    return {"product_id": product_id, "total_reviews": count, "average_rating": average}


def _review(session: Session, review_id: UUID, *, lock: bool = False) -> Review:
    statement = select(Review).where(Review.id == review_id)
    if lock:
        statement = statement.with_for_update()
    review = session.scalar(statement)
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    return review


@router.get("/reviews/{review_id}", response_model=ReviewRead)
def get_review(review_id: UUID, session: Session = Depends(get_session)) -> Review:
    return _review(session, review_id)


@router.post("/reviews", response_model=ReviewRead, status_code=201)
def create_review(
    payload: ReviewCreate,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
    client: PurchaseClient = Depends(get_purchase_client),
) -> Review:
    existing = session.scalar(select(Review.id).where(
        Review.customer_id == principal.user_id, Review.product_id == payload.product_id
    ))
    if existing is not None:
        raise HTTPException(status_code=409, detail="You already reviewed this product; edit the existing review")
    client.verify_product(payload.product_id)
    order_id = client.paid_order(principal.user_id, payload.product_id)
    review = Review(**payload.model_dump(), customer_id=principal.user_id, verified_order_id=order_id)
    session.add(review)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="A review for this customer and product already exists") from error
    session.refresh(review)
    return review


@router.patch("/reviews/{review_id}", response_model=ReviewRead)
def update_review(
    review_id: UUID,
    payload: ReviewUpdate,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
) -> Review:
    review = _review(session, review_id, lock=True)
    if review.customer_id != principal.user_id:
        raise HTTPException(status_code=404, detail="Review not found")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(review, field, value)
    session.commit()
    session.refresh(review)
    return review


@router.delete("/reviews/{review_id}", status_code=204)
def delete_review(
    review_id: UUID,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
) -> Response:
    review = _review(session, review_id, lock=True)
    if review.customer_id != principal.user_id and principal.role != "admin":
        raise HTTPException(status_code=404, detail="Review not found")
    session.delete(review)
    session.commit()
    return Response(status_code=204)


@router.get("/health", response_model=None)
def health(session: Session = Depends(get_session)) -> dict[str, str] | Response:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        session.rollback()
        return Response(content='{"status":"unhealthy","database":"unavailable"}', status_code=503, media_type="application/json")
    return {"status": "ok", "database": "ok"}
