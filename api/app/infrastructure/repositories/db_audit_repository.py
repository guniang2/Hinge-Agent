from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models.audit_log import AuditLog
from app.domain.repositories.audit_repository import AuditRepository
from app.infrastructure.models import AuditLogModel


class DBAuditRepository(AuditRepository):
    """PostgreSQL audit log repository."""

    def __init__(self, db_session: AsyncSession) -> None:
        self.db_session = db_session

    async def save(self, audit_log: AuditLog) -> None:
        """Persist audit log record."""
        self.db_session.add(AuditLogModel.from_domain(audit_log))
