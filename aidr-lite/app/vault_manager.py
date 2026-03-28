"""Manages per-request Vault instances for the anonymize/deanonymize cycle."""

from __future__ import annotations

import base64
import json
import threading
import time
import uuid
from typing import Any


class VaultManager:
    """Manages per-request Vault instances for anonymize/deanonymize."""

    TTL_SECONDS = 3600  # 1 hour
    MAX_VAULTS = 1000

    def __init__(self) -> None:
        self._vaults: dict[str, tuple[float, Any]] = {}  # id -> (created_at, vault)
        self._lock = threading.Lock()

    def create_vault(self) -> tuple[str, Any]:
        """Create a new Vault, return (vault_id, vault_instance)."""
        self._evict_expired()

        from llm_guard.vault import Vault

        vault_id = str(uuid.uuid4())
        vault = Vault()
        with self._lock:
            self._vaults[vault_id] = (time.monotonic(), vault)
        return vault_id, vault

    def get_vault(self, vault_id: str) -> Any | None:
        """Retrieve a vault by ID, returning None if expired."""
        with self._lock:
            entry = self._vaults.get(vault_id)
            if entry and (time.monotonic() - entry[0]) < self.TTL_SECONDS:
                return entry[1]
            return None

    def _evict_expired(self) -> None:
        """Remove expired vaults and enforce max size."""
        now = time.monotonic()
        with self._lock:
            expired = [
                k for k, (t, _) in self._vaults.items() if now - t > self.TTL_SECONDS
            ]
            for k in expired:
                del self._vaults[k]
            # Enforce max size by removing oldest entries
            while len(self._vaults) > self.MAX_VAULTS:
                oldest = min(self._vaults, key=lambda k: self._vaults[k][0])
                del self._vaults[oldest]

    def encode_fpe_context(self, vault_id: str) -> str:
        """Encode vault_id as base64 fpe_context string."""
        return base64.b64encode(
            json.dumps({"vault_id": vault_id}).encode()
        ).decode()

    def decode_fpe_context(self, fpe_context: str) -> str | None:
        """Decode fpe_context to get vault_id."""
        try:
            data = json.loads(base64.b64decode(fpe_context))
            return data.get("vault_id")
        except Exception:
            return None
