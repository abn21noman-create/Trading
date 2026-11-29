"""Optional Supabase PostgREST mirror adapter (Secret-driven, Paper-Only).

Security rules:
- Activated ONLY when BOTH `SUPABASE_URL` and `SUPABASE_SERVICE_ROLE_KEY` are
  provided via environment secrets (never hardcoded in source code).
- Never logs secret values.
- Local SQLite remains primary zero-setup store; Supabase sync mirrors records
  for cloud persistence and monitoring dashboards.
"""

from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger("paper_trading.supabase_sync")


class SupabaseSyncAdapter:
    """Best-effort REST sync to Supabase tables defined in 001_initial_schema.sql."""

    def __init__(self, supabase_url: str = "", service_role_key: str = "") -> None:
        self._base_url = supabase_url.strip().rstrip("/")
        self._key = service_role_key.strip()
        self.enabled: bool = bool(self._base_url and self._key)

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self._key,
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
            "Prefer": "return=minimal",
        }

    def insert_row(self, table: str, payload: dict[str, Any]) -> bool:
        if not self.enabled:
            return False
        url = f"{self._base_url}/rest/v1/{table}"
        try:
            with httpx.Client(timeout=4.0) as client:
                res = client.post(url, headers=self._headers(), json=payload)
                if res.status_code >= 400:
                    logger.warning("Supabase sync rejected for table=%s (HTTP %s)", table, res.status_code)
                    return False
                return True
        except Exception as exc:
            logger.warning("Supabase sync unavailable for table=%s (%s)", table, type(exc).__name__)
            return False

    def upsert_risk_config(self, limits_dict: dict[str, Any], updated_at: str) -> bool:
        if not self.enabled:
            return False
        url = f"{self._base_url}/rest/v1/risk_config?on_conflict=id"
        headers = self._headers()
        headers["Prefer"] = "resolution=merge-duplicates,return=minimal"
        try:
            with httpx.Client(timeout=4.0) as client:
                res = client.post(
                    url,
                    headers=headers,
                    json={"id": 1, "limits_json": limits_dict, "updated_at": updated_at},
                )
                return res.status_code < 400
        except Exception as exc:
            logger.warning("Supabase risk_config upsert failed (%s)", type(exc).__name__)
            return False
