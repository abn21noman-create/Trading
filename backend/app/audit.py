"""Append-only structured audit logging for monitoring and safety traceability."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from app.database import PaperDatabase
from app.models import AuditCategory, AuditLogEntry, AuditSeverity

logger = logging.getLogger("paper_trading.audit")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class AuditLogger:
    """Writes immutable audit records to persistence and structured application logs."""

    def __init__(self, db: PaperDatabase) -> None:
        self._db = db

    def record(
        self,
        category: AuditCategory,
        severity: AuditSeverity,
        event_code: str,
        message_bn: str,
        metadata: dict[str, Any] | None = None,
    ) -> AuditLogEntry:
        entry = AuditLogEntry(
            timestamp=utc_now_iso(),
            category=category,
            severity=severity,
            event_code=event_code,
            message_bn=message_bn,
            metadata=metadata or {},
        )
        entry.id = self._db.insert_audit_log(entry)
        log_fn = (
            logger.error
            if severity == "CRITICAL"
            else logger.warning
            if severity == "WARNING"
            else logger.info
        )
        log_fn("[%s] %s - %s (%s)", category, event_code, message_bn, entry.metadata)
        return entry
