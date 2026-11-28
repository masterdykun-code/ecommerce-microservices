from fastapi import FastAPI

from app.routers import router
from app.coupons import router as coupon_router
from app.reporting import router as reporting_router


app = FastAPI(
    title="Order Service",
    description="Checkout, product price snapshots, and inventory reservation orchestration.",
    version="1.0.0",
)
from app.operations import router as operations_router
app.include_router(operations_router)
app.include_router(router)
app.include_router(coupon_router)
app.include_router(reporting_router)

from app.audit import router as audit_router
app.include_router(audit_router)

from commerce_security.observability import instrument
telemetry = instrument(app, "order")
from app.metrics import BacklogCollector
telemetry.registry.register(BacklogCollector())
