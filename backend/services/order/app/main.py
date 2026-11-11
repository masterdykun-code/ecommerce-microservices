from fastapi import FastAPI

from app.routers import router


app = FastAPI(
    title="Order Service",
    description="Checkout, product price snapshots, and inventory reservation orchestration.",
    version="1.0.0",
)
app.include_router(router)
