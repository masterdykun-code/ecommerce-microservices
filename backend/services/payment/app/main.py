from fastapi import FastAPI

from app.routers import router


app = FastAPI(
    title="Payment Service (demo)",
    description="Deterministic simulated payments. No real money or card data is processed.",
    version="1.0.0",
)
app.include_router(router)

from commerce_security.observability import instrument
instrument(app, "payment")
