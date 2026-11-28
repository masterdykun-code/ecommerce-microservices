from fastapi import FastAPI

from app.routers import router


app = FastAPI(
    title="Product Service",
    description="Product catalog and inventory API for the e-commerce platform.",
    version="1.0.0",
)
from app.media import router as media_router

app.include_router(media_router)
app.include_router(router)

from app.audit import router as audit_router

app.include_router(audit_router)

from commerce_security.observability import instrument

instrument(app, "product")
