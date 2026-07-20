from typing import Protocol

from app.domain.models.audit_log import AuditLog


class AuditRepository(Protocol):
    """Audit log repository."""

    async def save(self, audit_log: AuditLog) -> None:
        """Persist an audit log record."""
        ...
