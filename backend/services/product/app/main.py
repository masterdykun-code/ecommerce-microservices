from fastapi import FastAPI

from app.routers import router


app = FastAPI(
    title="Product Service",
    description="Product catalog and inventory API for the e-commerce platform.",
    version="1.0.0",
)
app.include_router(router)
