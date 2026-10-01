"""Email-code limits per HoYoverse login, kept in the database (see sources/hoyolab.py:
CODE_REUSE_SECONDS). In memory they'd be forgotten by every restart or update, and the next
try would ask HoYoverse again, making its block on the account longer.

Rows are keyed by an HMAC of the login name's hash with a random key kept next to the
database, so a stored row can't be matched back to an email address by guessing.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlmodel import Session, delete

from app.storage.db import get_engine
from app.storage.models import LoginGuard, utcnow

KEEP_DAYS = 2  # longer than any limit it records


class DbLoginGuard:
    def __init__(self, key_file: Path):
        self.key_file = key_file
        self._key: bytes | None = None

    def _secret(self) -> bytes:
        if self._key is None:
            try:
                self._key = bytes.fromhex(self.key_file.read_text(encoding="ascii").strip())
            except (OSError, ValueError):
                self._key = secrets.token_bytes(32)
                self.key_file.parent.mkdir(parents=True, exist_ok=True)
                self.key_file.write_text(self._key.hex(), encoding="ascii")
        return self._key

    def _row_id(self, key: str) -> str:
        return hmac.new(self._secret(), key.encode(), hashlib.sha256).hexdigest()

    def get(self, key: str) -> dict[str, Any]:
        with Session(get_engine()) as s:
            row = s.get(LoginGuard, self._row_id(key))
            return json.loads(row.data) if row else {}

    def put(self, key: str, state: dict[str, Any]) -> None:
        with Session(get_engine()) as s:
            row_id = self._row_id(key)
            row = s.get(LoginGuard, row_id) or LoginGuard(account_hash=row_id, data="{}")
            row.data, row.updated_at = json.dumps(state), utcnow()
            s.add(row)
            s.commit()


def prune_login_guards(now: datetime | None = None) -> None:
    cutoff = (now or datetime.now(UTC)) - timedelta(days=KEEP_DAYS)
    with Session(get_engine()) as s:
        s.exec(delete(LoginGuard).where(LoginGuard.updated_at < cutoff))
        s.commit()
