STATUS_BY_CODE = {
    "NOT_FOUND": 404,
    "VALIDATION": 422,
    "INSUFFICIENT_FUNDS": 409,
    "IDEMPOTENCY_CONFLICT": 409,
    "ALREADY_REVERSED": 409,
    "NOT_REVERSIBLE": 409,
    "CARD_UID_TAKEN": 409,
    "ACTIVE_CARD_EXISTS": 409,
    "INVALID_CARD_TRANSITION": 409,
    "DUPLICATE": 409,
    "GUARDIAN_NOT_AUTHORISED": 403,
    "UNAUTHENTICATED": 401,
    "OTP_INVALID": 401,
    "OTP_RATE_LIMITED": 429,
    "TOPUP_LIMIT": 422,
    "BAD_SIGNATURE": 401,
    "PROVIDER_ERROR": 502,
    "PROVIDER_MISMATCH": 409,
    "DEVICE_UNAUTHORISED": 401,
    "DEVICE_CLOCK_SKEW": 401,
    "CARD_UNKNOWN": 404,
    "CARD_BLOCKED": 409,
    "WRONG_SCHOOL": 403,
    "ITEM_NOT_ALLOWED": 409,
    "ITEM_UNAVAILABLE": 409,
    "NO_MEAL_SESSION": 409,
    "MEAL_ALREADY_TAKEN": 409,
    "DAILY_LIMIT_EXCEEDED": 409,
    "SESSION_OVERLAP": 422,
    "ALREADY_VOIDED": 409,
    "STAGE_INVALID": 422,
    "NO_ROUTE": 409,
    "RECENT_TAP": 409,
    "PASS_ACTIVE": 409,
    "NO_PASS_PRICE": 409,
    "ALREADY_REVIEWED": 409,
    "PASS_UNKNOWN": 422,
}


class DomainError(Exception):
    """A business-rule failure with a stable code that maps to an HTTP status."""

    def __init__(self, code: str, detail: str, extra: dict | None = None):
        super().__init__(detail)
        self.code = code
        self.detail = detail
        # Extra JSON fields for the client, e.g. `menu_item_id` or `remaining_today`.
        self.extra = extra

    @property
    def status_code(self) -> int:
        return STATUS_BY_CODE.get(self.code, 400)


def not_found(what: str) -> DomainError:
    return DomainError("NOT_FOUND", f"{what} not found")
