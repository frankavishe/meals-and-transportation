"""Concurrent identical confirmations credit exactly once (SC-003)."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from sqlalchemy import func, select

from app.db import SessionLocal
from app.models import JournalEntry
from app.payments.base import SUCCEEDED, ProviderResult
from app.services import topups as service
from tests.factories import auth_headers, balances, key, make_guardian, make_student


def test_parallel_success_confirmations_post_one_entry(client):
    guardian = make_guardian(client)
    student = make_student(client, guardian=guardian)
    headers = {**auth_headers(client, guardian), "Idempotency-Key": key()}
    body = {"student_id": student["id"], "pocket": "MEALS", "amount": 5000,
            "payer_phone": "0712345678"}
    order_reference = client.post("/me/topups", json=body, headers=headers).json()[
        "order_reference"
    ]

    workers = 6
    barrier = Barrier(workers)

    def confirm(_):
        barrier.wait()
        with SessionLocal() as s:
            topup = service.apply_provider_result(
                s, order_reference, ProviderResult(status=SUCCEEDED, amount=5000)
            )
            return topup.status

    with ThreadPoolExecutor(workers) as pool:
        statuses = list(pool.map(confirm, range(workers)))

    assert statuses == ["SUCCEEDED"] * workers
    assert balances(client, student["id"])["meals"] == 5000
    with SessionLocal() as s:
        count = s.scalar(
            select(func.count()).select_from(JournalEntry).where(JournalEntry.entry_type == "TOPUP")
        )
    assert count == 1
