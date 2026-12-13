from fastapi import FastAPI

from app.routers import router
from app.ipn import router as ipn_router
from app.sessions import router as session_router
from app.refund_history import router as refund_router


app = FastAPI(
    title="Payment Service",
    description="VNPAY Sandbox sessions and signed payment notifications. Mock provider is development-only.",
    version="1.0.0",
)
from app.admin import router as admin_router

app.include_router(refund_router)
app.include_router(admin_router)
app.include_router(session_router)
app.include_router(ipn_router)
app.include_router(router)

from commerce_security.observability import instrument

instrument(app, "payment")
