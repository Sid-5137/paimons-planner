"""One-time codes that let the browser helper (extension/) link a HoYoLAB login to the right
private profile on a hosted site.

The site asks for a code for the visitor's profile and puts it in the page address; the
helper reads it from the open tab and sends it back with the login cookies. A code works
once, expires after CODE_TTL seconds, and carries no other meaning.
"""

from __future__ import annotations

import secrets
import time

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I/L: easy to read and type
CODE_LENGTH = 10  # about 49 bits
CODE_TTL = 600
MAX_PER_PROFILE = 3


def normalize(code: str) -> str:
    return "".join(ch for ch in code.upper() if ch in ALPHABET)


class HelperCodes:
    def __init__(self, clock=time.monotonic) -> None:
        self.clock = clock
        self._codes: dict[str, tuple[str, float]] = {}  # code → (profile id, expiry)

    def _expire(self) -> None:
        now = self.clock()
        for code in [c for c, (_, until) in self._codes.items() if until <= now]:
            del self._codes[code]

    def create(self, profile_id: str) -> str:
        self._expire()
        # Codes are kept in creation order, so this profile's oldest come first.
        mine = [code for code, (pid, _) in self._codes.items() if pid == profile_id]
        for code in mine[: max(0, len(mine) - MAX_PER_PROFILE + 1)]:
            del self._codes[code]  # keep only the newest few per profile
        code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
        self._codes[code] = (profile_id, self.clock() + CODE_TTL)
        return code

    def peek(self, code: str) -> str | None:
        """The profile the code belongs to, or None, without using the code up."""
        self._expire()
        entry = self._codes.get(normalize(code))
        return entry[0] if entry else None

    def redeem(self, code: str) -> str | None:
        """The profile the code belongs to, or None. A code works only once."""
        self._expire()
        entry = self._codes.pop(normalize(code), None)
        return entry[0] if entry else None
