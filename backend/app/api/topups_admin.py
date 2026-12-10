"""School admin: read-only top-up list (spec US4). Staff auth arrives in Phase 7."""

from typing import Annotated, Literal

from fastapi import APIRouter, Query

from app.api.deps import DbSession
from app.schemas.topups import AdminTopUpOut, TopUpPage
from app.services import topups as topup_service

router = APIRouter(prefix="/admin/topups", tags=["admin"])

Status = Literal["PENDING", "SUCCEEDED", "FAILED", "EXPIRED"]


@router.get("", response_model=TopUpPage)
def list_topups(
    session: DbSession,
    status: Status | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    items, total = topup_service.admin_page(
        session, status=status, page=page, page_size=page_size
    )
    return TopUpPage(
        items=[AdminTopUpOut.build(t) for t in items], page=page, page_size=page_size, total=total
    )
