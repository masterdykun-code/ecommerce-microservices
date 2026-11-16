from fastapi import FastAPI

from app.routers import router
from app.coupons import router as coupon_router
from app.reporting import router as reporting_router


app = FastAPI(
    title="Order Service",
    description="Checkout, product price snapshots, and inventory reservation orchestration.",
    version="1.0.0",
)
app.include_router(router)
app.include_router(coupon_router)
app.include_router(reporting_router)
