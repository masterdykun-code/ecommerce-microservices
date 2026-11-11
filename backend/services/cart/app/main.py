from fastapi import FastAPI

from app.routers import router


app = FastAPI(
    title="Cart Service",
    description="Customer shopping carts for the e-commerce platform.",
    version="1.0.0",
)
app.include_router(router)
