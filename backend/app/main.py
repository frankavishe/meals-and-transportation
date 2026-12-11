from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    auth,
    canteens_admin,
    cards,
    dev,
    guardian,
    guardians,
    ledger,
    offline_admin,
    schools,
    students,
    terminal_canteen,
    terminal_daladala,
    topups_admin,
    transit_admin,
    webhooks,
)
from app.config import settings
from app.db import database_ok
from app.ledger.errors import DomainError

app = FastAPI(title=settings.app_name)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(DomainError)
def domain_error_handler(_: Request, exc: DomainError) -> JSONResponse:
    content = {**jsonable_encoder(exc.extra or {}), "detail": exc.detail, "code": exc.code}
    return JSONResponse(status_code=exc.status_code, content=content)


@app.exception_handler(RequestValidationError)
def validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"detail": jsonable_encoder(exc.errors()), "code": "VALIDATION"},
    )


for module in (
    schools,
    guardians,
    students,
    cards,
    ledger,
    auth,
    guardian,
    topups_admin,
    canteens_admin,
    terminal_canteen,
    transit_admin,
    terminal_daladala,
    offline_admin,
    webhooks,
    dev,
):
    app.include_router(module.router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "database": "ok" if database_ok() else "unavailable"}
