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
}


class DomainError(Exception):
    """A business-rule failure with a stable code that maps to an HTTP status."""

    def __init__(self, code: str, detail: str):
        super().__init__(detail)
        self.code = code
        self.detail = detail

    @property
    def status_code(self) -> int:
        return STATUS_BY_CODE.get(self.code, 400)


def not_found(what: str) -> DomainError:
    return DomainError("NOT_FOUND", f"{what} not found")
