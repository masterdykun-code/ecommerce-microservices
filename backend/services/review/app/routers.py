from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID

from commerce_security import Principal, get_principal, require_admin
from commerce_security.photos import PhotoForm, photo_response, prepare_photos
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.clients import PurchaseClient, get_purchase_client, review_names
from app.database import get_session
from app.models import Review, ReviewPhoto, AdminAudit
from app.schemas import (
    ReviewCreate,
    ReviewRead,
    ReviewSummary,
    ReviewUpdate,
    ReviewReply,
    ReviewAdminPage,
)


router = APIRouter()


def present_reviews(rows: list[Review]) -> list[ReviewRead]:
    names = review_names({row.customer_id for row in rows})
    result = []
    for row in rows:
        item = ReviewRead.model_validate(row)
        item.customer_name = names.get(str(row.customer_id))
        result.append(item)
    return result


def present_review(row: Review) -> ReviewRead:
    return present_reviews([row])[0]


@router.get("/reviews", response_model=list[ReviewRead])
def list_reviews(
    product_id: int = Query(gt=0, le=2147483647),
    rating: int | None = Query(default=None, ge=1, le=5),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
) -> list[ReviewRead]:
    rows = list(
        session.scalars(
            select(Review)
            .where(Review.product_id == product_id, *([Review.rating == rating] if rating else []))
            .order_by(Review.created_at.desc(), Review.id)
            .offset(offset)
            .limit(limit)
        )
    )

    return present_reviews(rows)


@router.get("/reviews/summary", response_model=ReviewSummary)
def review_summary(
    product_id: int = Query(gt=0, le=2147483647), session: Session = Depends(get_session)
) -> dict:
    count, total = session.execute(
        select(func.count(Review.id), func.sum(Review.rating)).where(
            Review.product_id == product_id
        )
    ).one()
    average = (
        (Decimal(total) / Decimal(count)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if count
        else None
    )
    return {"product_id": product_id, "total_reviews": count, "average_rating": average}


def _review(session: Session, review_id: UUID, *, lock: bool = False) -> Review:
    statement = select(Review).where(Review.id == review_id)
    if lock:
        statement = statement.with_for_update()
    review = session.scalar(statement)
    if review is None:
        raise HTTPException(status_code=404, detail="Review not found")
    return review


@router.get("/reviews/mine", response_model=ReviewRead | None)
def own_review(
    product_id: int = Query(gt=0),
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
):
    row = session.scalar(
        select(Review).where(
            Review.product_id == product_id, Review.customer_id == principal.user_id
        )
    )
    return present_review(row) if row else None


@router.get(
    "/reviews/admin/list", response_model=ReviewAdminPage, dependencies=[Depends(require_admin)]
)
def admin_reviews(
    product_id: int | None = Query(None, gt=0),
    rating: int | None = Query(None, ge=1, le=5),
    search: str | None = Query(None, max_length=100),
    has_reply: bool | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    session: Session = Depends(get_session),
):
    filters = []
    if product_id is not None:
        filters.append(Review.product_id == product_id)
    if rating is not None:
        filters.append(Review.rating == rating)
    if search and search.strip():
        filters.append(Review.comment.ilike("%" + search.strip() + "%"))
    if has_reply is not None:
        filters.append(
            Review.reply_comment.is_not(None) if has_reply else Review.reply_comment.is_(None)
        )
    total = session.scalar(select(func.count()).select_from(Review).where(*filters))
    items = list(
        session.scalars(
            select(Review)
            .where(*filters)
            .order_by(Review.created_at.desc(), Review.id)
            .offset(offset)
            .limit(limit)
        )
    )
    return {"items": present_reviews(items), "total": total, "offset": offset, "limit": limit}


@router.put("/reviews/{review_id}/reply", response_model=ReviewRead)
def reply_review(
    review_id: UUID,
    payload: ReviewReply,
    principal: Principal = Depends(require_admin),
    session: Session = Depends(get_session),
):
    review = _review(session, review_id, lock=True)
    session.add(
        AdminAudit(
            actor_id=principal.user_id,
            action="REVIEW_REPLIED",
            target_id=str(review.id),
            changed_fields=["reply_comment"],
        )
    )
    review.reply_comment, review.reply_by = payload.comment, principal.user_id
    review.replied_at = datetime.now(timezone.utc)
    session.commit()
    session.refresh(review)
    return present_review(review)


@router.delete(
    "/reviews/{review_id}/reply", response_model=ReviewRead, dependencies=[Depends(require_admin)]
)
def delete_reply(
    review_id: UUID, session: Session = Depends(get_session), principal=Depends(require_admin)
):
    review = _review(session, review_id, lock=True)
    session.add(
        AdminAudit(
            actor_id=principal.user_id,
            action="REVIEW_REPLY_DELETED",
            target_id=str(review.id),
            changed_fields=["reply_comment"],
        )
    )
    review.reply_comment, review.reply_by, review.replied_at = None, None, None
    session.commit()
    session.refresh(review)
    return present_review(review)


@router.get("/reviews/{review_id}/images/{image_id}", response_class=Response)
def review_image(review_id: UUID, image_id: UUID, session: Session = Depends(get_session)):
    data = session.scalar(
        select(ReviewPhoto.data).where(
            ReviewPhoto.review_id == review_id, ReviewPhoto.id == image_id
        )
    )
    return photo_response(data)


@router.get("/reviews/{review_id}", response_model=ReviewRead)
def get_review(review_id: UUID, session: Session = Depends(get_session)) -> ReviewRead:
    return present_review(_review(session, review_id))


@router.post("/reviews/with-images", response_model=ReviewRead, status_code=201)
def create_with_images(
    principal: Principal = Depends(get_principal),
    form: PhotoForm = Depends(),
    session: Session = Depends(get_session),
    client: PurchaseClient = Depends(get_purchase_client),
):
    return _create_review(form.parse(ReviewCreate), principal, session, client, form.images)


@router.post("/reviews", response_model=ReviewRead, status_code=201)
def create_review(
    payload: ReviewCreate,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
    client: PurchaseClient = Depends(get_purchase_client),
) -> ReviewRead:
    return _create_review(payload, principal, session, client, [])


def _create_review(payload, principal, session, client, files):
    existing = session.scalar(
        select(Review.id).where(
            Review.customer_id == principal.user_id, Review.product_id == payload.product_id
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=409, detail="You already reviewed this product; edit the existing review"
        )
    client.verify_product(payload.product_id)
    order_id = client.paid_order(principal.user_id, payload.product_id)
    review = Review(
        **payload.model_dump(),
        customer_id=principal.user_id,
        verified_order_id=order_id,
        photos=[
            ReviewPhoto(position=index, data=data)
            for index, (_, data) in enumerate(prepare_photos(files))
        ],
    )
    session.add(review)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="A review for this customer and product already exists"
        ) from error
    session.refresh(review)
    return present_review(review)


@router.patch("/reviews/{review_id}/with-images", response_model=ReviewRead)
def update_with_images(
    review_id: UUID,
    principal: Principal = Depends(get_principal),
    form: PhotoForm = Depends(),
    session: Session = Depends(get_session),
):
    return _update_review(review_id, form.parse(ReviewUpdate), principal, session, form.images)


@router.patch("/reviews/{review_id}", response_model=ReviewRead)
def update_review(
    review_id: UUID,
    payload: ReviewUpdate,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
) -> ReviewRead:
    return _update_review(review_id, payload, principal, session, [])


def _update_review(review_id, payload, principal, session, files):
    review = _review(session, review_id, lock=True)
    if review.customer_id != principal.user_id:
        raise HTTPException(status_code=404, detail="Review not found")
    changes = payload.model_dump(exclude_unset=True)
    keep = changes.pop("keep_image_ids", review.image_ids)
    existing = {photo.id: photo for photo in review.photos}
    if len(set(keep)) != len(keep) or not set(keep).issubset(existing):
        raise HTTPException(422, "Ảnh được giữ lại phải thuộc đánh giá này.")
    photos_changed = bool(files) or keep != review.image_ids
    if photos_changed:
        added = prepare_photos(files, kept=len(keep))
        photos = [existing[uid] for uid in keep]
        photos.extend(ReviewPhoto(data=data) for _, data in added)
        for index, photo in enumerate(photos):
            photo.position = index
        review.photos = photos
        review.updated_at = datetime.now(timezone.utc)
    if photos_changed or any(getattr(review, field) != value for field, value in changes.items()):
        # A reply to an old version must not be presented as answering the edited review.
        review.reply_comment, review.reply_by, review.replied_at = None, None, None
    for field, value in changes.items():
        setattr(review, field, value)
    session.commit()
    session.refresh(review)
    return present_review(review)


@router.delete("/reviews/{review_id}", status_code=204)
def delete_review(
    review_id: UUID,
    principal: Principal = Depends(get_principal),
    session: Session = Depends(get_session),
) -> Response:
    review = _review(session, review_id, lock=True)
    if review.customer_id != principal.user_id and principal.role != "admin":
        raise HTTPException(status_code=404, detail="Review not found")
    session.add(
        AdminAudit(
            actor_id=principal.user_id,
            action="REVIEW_DELETED",
            target_id=str(review.id),
            changed_fields=[],
        )
    )
    session.delete(review)
    session.commit()
    return Response(status_code=204)


@router.get("/health", response_model=None)
def health(session: Session = Depends(get_session)) -> dict[str, str] | Response:
    try:
        session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        session.rollback()
        return Response(
            content='{"status":"unhealthy","database":"unavailable"}',
            status_code=503,
            media_type="application/json",
        )
    return {"status": "ok", "database": "ok"}
