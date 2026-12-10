"""post_entry(commit=False) lets a caller post atomically with its own row changes."""

from sqlalchemy import func, select

from app.db import SessionLocal
from app.ledger import service as ledger
from app.models import JournalEntry
from app.models.ledger import DEV_CREDIT, TOPUP_CLEARING
from tests.factories import key, make_student


def _entries() -> int:
    with SessionLocal() as s:
        return s.scalar(select(func.count()).select_from(JournalEntry))


def _lines(session, student_id, amount):
    clearing = ledger.system_account(session, TOPUP_CLEARING)
    pocket = ledger.pocket_account(session, student_id, "MEALS")
    return [(clearing.id, -amount), (pocket.id, amount)]


def test_commit_false_then_rollback_discards_entry(client, db):
    student = make_student(client)
    ledger.post_entry(
        db,
        key=key(),
        entry_type=DEV_CREDIT,
        description="x",
        postings=_lines(db, student["id"], 1000),
        payload={"n": 1},
        commit=False,
    )
    assert _entries() == 0  # not visible to other sessions yet
    db.rollback()
    assert _entries() == 0


def test_commit_false_then_commit_persists(client, db):
    student = make_student(client)
    entry, replayed = ledger.post_entry(
        db,
        key=key(),
        entry_type=DEV_CREDIT,
        description="x",
        postings=_lines(db, student["id"], 1000),
        payload={"n": 2},
        commit=False,
    )
    assert not replayed and entry.id is not None
    db.commit()
    assert _entries() == 1


def test_default_commits(client, db):
    student = make_student(client)
    ledger.post_entry(
        db,
        key=key(),
        entry_type=DEV_CREDIT,
        description="x",
        postings=_lines(db, student["id"], 1000),
        payload={"n": 3},
    )
    assert _entries() == 1


def test_reverse_entry_commit_false(client, db):
    student = make_student(client)
    entry, _ = ledger.post_entry(
        db,
        key=key(),
        entry_type=DEV_CREDIT,
        description="x",
        postings=_lines(db, student["id"], 1000),
        payload={"n": 4},
    )
    reversal, replayed = ledger.reverse_entry(
        db, key=key(), entry_id=entry.id, reason="oops", commit=False
    )
    assert not replayed and reversal.reverses_entry_id == entry.id
    assert _entries() == 1  # the reversal is not visible yet
    db.commit()
    assert _entries() == 2
