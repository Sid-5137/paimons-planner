"""Admins on the public site: a profile the owner marked as admin, unlocked with a passcode.

The owner (on their own address) marks a profile as admin and sets its passcode. On the public
site that profile then enters the passcode to get an admin session: a random token, kept only in
this process's memory (a restart means entering the passcode again), that expires on its own.
Both the session token and the profile's own key must match, so a leaked token alone is useless.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import time
from collections.abc import Callable

SESSION_SECONDS = 12 * 3600
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


def hash_passcode(passcode: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(passcode.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def check_passcode(passcode: str, stored: str | None) -> bool:
    try:
        kind, salt, digest = (stored or "").split("$")
    except ValueError:
        return False
    if kind != "scrypt":
        return False
    candidate = hashlib.scrypt(passcode.encode(), salt=bytes.fromhex(salt), **_SCRYPT)
    return hmac.compare_digest(candidate.hex(), digest)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class AdminSessions:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self._sessions: dict[str, tuple[str, float]] = {}  # token hash → (profile id, until)

    def create(self, profile_id: str) -> str:
        self._expire()
        token = secrets.token_urlsafe(32)
        self._sessions[_token_hash(token)] = (profile_id, self.clock() + SESSION_SECONDS)
        return token

    def profile_for(self, token: str) -> str | None:
        found = self._sessions.get(_token_hash(token))
        if found and self.clock() < found[1]:
            return found[0]
        return None

    def drop(self, token: str) -> None:
        self._sessions.pop(_token_hash(token), None)

    def drop_profile(self, profile_id: str) -> None:
        for key in [k for k, v in self._sessions.items() if v[0] == profile_id]:
            del self._sessions[key]

    def _expire(self) -> None:
        now = self.clock()
        for key in [k for k, v in self._sessions.items() if now >= v[1]]:
            del self._sessions[key]
