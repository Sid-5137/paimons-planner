"""Encryption for stored login tokens (HoYoLAB cookies).

The key comes from PP_SECRET_KEY (hosted mode) or is generated once and kept in the OS
credential store (Windows Credential Manager on Windows). Without either, linking still
works for the current session but nothing is saved.
"""

from __future__ import annotations

import json
import logging
import os

from cryptography.fernet import Fernet, InvalidToken

log = logging.getLogger(__name__)

KEYRING_SERVICE = "paimons-planner"
KEYRING_NAME = "token-encryption-key"


class SecretBox:
    def __init__(self, key: str | bytes):
        self._fernet = Fernet(key if isinstance(key, bytes) else key.encode())

    def seal(self, data: dict[str, str]) -> str:
        return self._fernet.encrypt(json.dumps(data).encode()).decode()

    def open(self, token: str) -> dict[str, str]:
        try:
            return json.loads(self._fernet.decrypt(token.encode()))
        except InvalidToken as exc:
            raise ValueError("Stored login can't be decrypted (the key changed).") from exc


def load_secret_box() -> SecretBox | None:
    env_key = os.environ.get("PP_SECRET_KEY")
    if env_key:
        return SecretBox(env_key)
    try:
        import keyring

        key = keyring.get_password(KEYRING_SERVICE, KEYRING_NAME)
        if not key:
            key = Fernet.generate_key().decode()
            keyring.set_password(KEYRING_SERVICE, KEYRING_NAME, key)
        return SecretBox(key)
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "No secure key storage available (%s); links won't be saved.", type(exc).__name__
        )
        return None
