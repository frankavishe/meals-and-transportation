"""ClickPesa payload checksum (docs.clickpesa.com, "Checksum").

1. drop `checksum` / `checksumMethod`; 2. sort object keys recursively;
3. serialise compactly (as JavaScript's JSON.stringify does: no spaces, non-ASCII kept);
4. HMAC-SHA256 with the checksum key, lowercase hex.
"""

import hashlib
import hmac
import json
from typing import Any

EXCLUDED = ("checksum", "checksumMethod")


def _sorted(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _sorted(value[k]) for k in sorted(value)}
    if isinstance(value, list):
        return [_sorted(v) for v in value]
    return value


def canonical_json(payload: dict) -> str:
    return json.dumps(_sorted(payload), separators=(",", ":"), ensure_ascii=False)


def compute_checksum(payload: dict, key: str) -> str:
    body = {k: v for k, v in payload.items() if k not in EXCLUDED}
    return hmac.new(key.encode(), canonical_json(body).encode(), hashlib.sha256).hexdigest()


def verify_checksum(payload: dict, key: str) -> bool:
    received = payload.get("checksum")
    if not key or not isinstance(received, str) or not received:
        return False
    return hmac.compare_digest(compute_checksum(payload, key), received.lower())
