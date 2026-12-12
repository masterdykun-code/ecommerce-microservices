from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.admin_customers import router as admin_customers_router
from app.routers import router


app = FastAPI(
    title="Auth Service",
    description="Customer registration, login, and JWT access tokens.",
    version="1.0.0",
)
app.include_router(router)
app.include_router(admin_customers_router)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, error: RequestValidationError):
    # Validation messages must not echo passwords or rejected credential bodies.
    details = [
        {"loc": item["loc"], "type": item["type"], "msg": item["msg"]} for item in error.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": details})


from app.phone import router as phone_router

app.include_router(phone_router)

from commerce_security.observability import instrument

instrument(app, "auth")
