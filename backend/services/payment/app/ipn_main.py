"""Run the Payment Service notification API in its own container."""

from fastapi import FastAPI

from app.ipn import router
from app.routers import health


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(router)
app.get("/health", response_model=None)(health)
