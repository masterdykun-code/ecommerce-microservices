from fastapi import FastAPI

from app.routers import router


app = FastAPI(title="Review Service", description="Product reviews from verified paid purchases.", version="1.0.0")
app.include_router(router)
