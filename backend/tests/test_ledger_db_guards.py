"""The database itself refuses unbalanced or mutated ledger data (constitution Principle II)."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db import engine


def _system_account(conn, kind: str) -> uuid.UUID:
    return conn.execute(
        text("SELECT id FROM accounts WHERE kind = :k AND student_id IS NULL"), {"k": kind}
    ).scalar_one()


def _insert_entry(conn, lines: list[tuple[uuid.UUID, int]]) -> uuid.UUID:
    entry_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO journal_entries (id, entry_type, description, idempotency_key, "
            "request_hash) VALUES (:id, 'DEV_CREDIT', 'raw', :key, 'x')"
        ),
        {"id": entry_id, "key": str(entry_id)},
    )
    for account_id, amount in lines:
        conn.execute(
            text("INSERT INTO postings (entry_id, account_id, amount) VALUES (:e, :a, :m)"),
            {"e": entry_id, "a": account_id, "m": amount},
        )
    return entry_id


def test_balanced_entry_commits():
    with engine.begin() as conn:
        a = _system_account(conn, "TOPUP_CLEARING")
        b = _system_account(conn, "MERCHANT_PAYABLE")
        _insert_entry(conn, [(a, -500), (b, 500)])
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM postings")).scalar_one() == 2


def test_unbalanced_entry_rejected_at_commit():
    with pytest.raises(DBAPIError, match="unbalanced"), engine.begin() as conn:
        a = _system_account(conn, "TOPUP_CLEARING")
        b = _system_account(conn, "MERCHANT_PAYABLE")
        _insert_entry(conn, [(a, -500), (b, 400)])


def test_single_line_entry_rejected():
    with pytest.raises(DBAPIError, match="unbalanced"), engine.begin() as conn:
        a = _system_account(conn, "TOPUP_CLEARING")
        _insert_entry(conn, [(a, 500)])


def test_entry_without_postings_rejected():
    with pytest.raises(DBAPIError, match="unbalanced"), engine.begin() as conn:
        _insert_entry(conn, [])


def test_zero_amount_rejected():
    with pytest.raises(DBAPIError), engine.begin() as conn:
        a = _system_account(conn, "TOPUP_CLEARING")
        b = _system_account(conn, "MERCHANT_PAYABLE")
        _insert_entry(conn, [(a, 0), (b, 0)])


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE postings SET amount = amount * 2",
        "DELETE FROM postings",
        "UPDATE journal_entries SET description = 'edited'",
        "DELETE FROM journal_entries",
        "TRUNCATE postings CASCADE",
    ],
)
def test_ledger_is_append_only(sql):
    with engine.begin() as conn:
        a = _system_account(conn, "TOPUP_CLEARING")
        b = _system_account(conn, "MERCHANT_PAYABLE")
        _insert_entry(conn, [(a, -500), (b, 500)])
    with pytest.raises(DBAPIError, match="append-only"), engine.begin() as conn:
        conn.execute(text(sql))
