"""Test harness: a real PostgreSQL database `kadi_test` on the dev server (port 5433).

The ledger's guarantees live partly in the database (triggers, constraints), so tests
run against Postgres, not SQLite. Tests commit for real (concurrency needs it); each
test starts from empty tables plus the seeded system accounts.
"""

import os

from sqlalchemy.engine import make_url

_base_url = make_url(
    os.environ.get("DATABASE_URL", "postgresql+psycopg://kadi:kadi@localhost:5433/kadi")
)
TEST_URL = _base_url.set(database="kadi_test")
os.environ["DATABASE_URL"] = TEST_URL.render_as_string(hide_password=False)
os.environ["APP_ENV"] = "dev"

from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.db import SessionLocal, engine
from app.main import app

TABLES = (
    "offline_exceptions, sync_rejections, offline_limit_defaults, "
    "rides, transit_passes, fare_bands, route_stages, vehicles, routes, conductors, operators, "
    "sale_items, sales, device_nonces, devices, student_allergens, menu_items, meal_sessions, "
    "canteens, guardian_otps, topups, postings, journal_entries, cards, accounts, "
    "student_guardians, students, guardians, schools"
)


@pytest.fixture(scope="session", autouse=True)
def _test_database():
    admin = create_engine(_base_url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text("DROP DATABASE IF EXISTS kadi_test WITH (FORCE)"))
        conn.execute(text("CREATE DATABASE kadi_test"))
    admin.dispose()

    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(cfg, "head")
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_tables(_test_database):
    with engine.begin() as conn:
        conn.execute(text("SET LOCAL session_replication_role = replica"))
        conn.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
        conn.execute(
            text(
                "INSERT INTO accounts (id, kind) VALUES "
                "(gen_random_uuid(), 'TOPUP_CLEARING'), "
                "(gen_random_uuid(), 'MERCHANT_PAYABLE'), "
                "(gen_random_uuid(), 'OPERATOR_PAYABLE')"
            )
        )
        conn.execute(
            text(
                "INSERT INTO offline_limit_defaults (pocket, amount) "
                "VALUES ('MEALS', 2000), ('TRANSIT', 1000)"
            )
        )
    yield


@pytest.fixture
def db():
    with SessionLocal() as session:
        yield session


@pytest.fixture
def client():
    return TestClient(app)
