"""Sync of queued offline taps (spec 005, research R4).

Taps are handled one by one in sequence order, each in its own transaction, so one bad tap
never undoes the others. Each gets exactly one result: POSTED, POSTED_WITH_EXCEPTION,
DUPLICATE or REJECTED. A rejected tap is stored, and sending it again returns the stored
rejection.
"""

import uuid
from collections.abc import Callable
from datetime import datetime

from pydantic import BaseModel, ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.ledger.errors import DomainError
from app.models import Device, OfflineException, SyncRejection
from app.models.offline import REJECTION_CODES
from app.schemas.common import DAR
from app.schemas.offline import CanteenTapContent, DaladalaTapContent, SyncIn, SyncTapIn
from app.services import canteen, offline, transit


def _now() -> datetime:
    # Looked up at call time, so tests can patch app.services.offline.clock.
    return offline.clock().astimezone(DAR)


def _stored_rejection(session: Session, device_id: uuid.UUID, client_id: uuid.UUID):
    return session.scalar(
        select(SyncRejection).where(
            SyncRejection.device_id == device_id, SyncRejection.client_id == client_id
        )
    )


def _reject(session: Session, device: Device, tap: SyncTapIn, code: str, detail: str) -> dict:
    session.rollback()
    session.execute(
        insert(SyncRejection)
        .values(
            id=uuid.uuid4(),
            device_id=device.id,
            client_id=tap.client_id,
            seq=tap.seq,
            tapped_at=tap.tapped_at,
            code=code,
            detail=detail[:300],
            payload=tap.model_dump(mode="json"),
        )
        .on_conflict_do_nothing(constraint="uq_sync_rejections_device_client")
    )
    session.commit()
    stored = _stored_rejection(session, device.id, tap.client_id)
    return _rejected(tap.client_id, tap.seq, stored.code, stored.detail)


def _rejected(client_id, seq, code, detail) -> dict:
    return {"client_id": client_id, "seq": seq, "outcome": "REJECTED", "code": code, "detail": detail}


def _codes(session: Session, *, sale_id=None, ride_id=None) -> list[str]:
    query = select(OfflineException.codes)
    query = query.where(
        OfflineException.sale_id == sale_id if sale_id else OfflineException.ride_id == ride_id
    )
    return list(session.scalar(query) or [])


def _validation_detail(exc: ValidationError) -> str:
    first = exc.errors()[0]
    where = ".".join(str(p) for p in first.get("loc", ()))
    return f"{where}: {first.get('msg', 'invalid')}" if where else first.get("msg", "invalid")


def _run(
    session: Session,
    device: Device,
    body: SyncIn,
    content_model: type[BaseModel],
    post: Callable[[BaseModel, SyncTapIn, offline.OfflineTap], tuple[object, bool]],
    exception_key: str,
) -> dict:
    synced_at = _now()
    results = []
    for tap in body.taps:
        stored = _stored_rejection(session, device.id, tap.client_id)
        if stored is not None:
            results.append(_rejected(tap.client_id, tap.seq, stored.code, stored.detail))
            continue
        try:
            content = content_model.model_validate(tap.model_extra or {})
        except ValidationError as exc:
            results.append(_reject(session, device, tap, "VALIDATION", _validation_detail(exc)))
            continue
        where = offline.OfflineTap(
            seq=tap.seq,
            tapped_at=tap.tapped_at,
            snapshot_issued_at=tap.snapshot_issued_at,
            synced_at=synced_at,
        )
        try:
            record, replayed = post(content, tap, where)
        except DomainError as exc:
            if exc.code not in REJECTION_CODES:
                raise
            results.append(_reject(session, device, tap, exc.code, exc.detail))
            continue
        codes = _codes(session, **{exception_key: record.id})
        if replayed:
            outcome = "DUPLICATE"
        else:
            outcome = "POSTED_WITH_EXCEPTION" if codes else "POSTED"
        results.append(
            {
                "client_id": tap.client_id,
                "seq": tap.seq,
                "outcome": outcome,
                "id": record.id,
                "exceptions": codes,
            }
        )

    fresh = session.get(Device, device.id, with_for_update=True)
    fresh.last_sync_at = synced_at
    fresh.reported_queue_length = body.queue_length - len(body.taps)
    session.commit()
    return {"synced_at": synced_at, "results": results}


def sync_canteen(session: Session, device: Device, body: SyncIn) -> dict:
    def post(content: CanteenTapContent, tap: SyncTapIn, where: offline.OfflineTap):
        return canteen.charge_offline(
            session,
            device=device,
            card_uid=content.card_uid,
            items=[(line.menu_item_id, line.qty, line.unit_price) for line in content.items],
            client_sale_id=tap.client_id,
            tap=where,
        )

    return _run(session, device, body, CanteenTapContent, post, "sale_id")


def sync_daladala(session: Session, device: Device, body: SyncIn) -> dict:
    def post(content: DaladalaTapContent, tap: SyncTapIn, where: offline.OfflineTap):
        return transit.ride_offline(
            session,
            device=device,
            card_uid=content.card_uid,
            route_id=content.route_id,
            boarding_seq=content.boarding_seq,
            alighting_seq=content.alighting_seq,
            fare=content.fare,
            pass_id=content.pass_id,
            client_ride_id=tap.client_id,
            tap=where,
        )

    return _run(session, device, body, DaladalaTapContent, post, "ride_id")
