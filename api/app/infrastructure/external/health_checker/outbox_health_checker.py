import logging
from datetime import datetime
from typing import Any

from app.application.services.session_event_outbox_service import SessionEventOutboxService
from app.domain.external.health_checker import HealthChecker
from app.domain.models.health_status import HealthStatus
from core.config import get_settings

logger = logging.getLogger(__name__)


class OutboxHealthChecker(HealthChecker):
    """Health checker for session event outbox relay."""

    def __init__(self, outbox_service: SessionEventOutboxService) -> None:
        self._outbox_service = outbox_service
        self._settings = get_settings()

    async def check(self) -> HealthStatus:
        try:
            snapshot = await self._outbox_service.get_monitoring_snapshot()
            problems = self._build_problems(snapshot)
            details = self._format_details(snapshot)
            if problems:
                return HealthStatus(
                    service="outbox",
                    status="error",
                    details=f"{'; '.join(problems)} | {details}",
                )
            return HealthStatus(service="outbox", status="ok", details=details)
        except Exception as e:
            logger.error(f"Outbox健康检查失败: {str(e)}")
            return HealthStatus(service="outbox", status="error", details=str(e))

    def _build_problems(self, snapshot: dict[str, Any]) -> list[str]:
        problems: list[str] = []
        active_count = int(snapshot.get("active_count") or 0)
        dead_letter_count = int(snapshot.get("dead_letter_count") or 0)
        oldest_age = snapshot.get("oldest_active_age_seconds")

        if self._settings.outbox_worker_enabled and not snapshot.get("worker_running"):
            problems.append("worker未运行")
        if active_count > self._settings.outbox_pending_alert_threshold:
            problems.append(f"待投递事件积压{active_count}条")
        if oldest_age is not None and oldest_age > self._settings.outbox_oldest_pending_alert_seconds:
            problems.append(f"最老待投递事件等待{oldest_age}秒")
        if dead_letter_count > self._settings.outbox_dead_letter_alert_threshold:
            problems.append(f"死信事件{dead_letter_count}条")
        return problems

    @staticmethod
    def _format_details(snapshot: dict[str, Any]) -> str:
        def normalize(value: Any) -> Any:
            if isinstance(value, datetime):
                return value.isoformat()
            return value

        compact = {
            "worker_running": snapshot.get("worker_running"),
            "active_count": snapshot.get("active_count"),
            "due_count": snapshot.get("due_count"),
            "pending_count": snapshot.get("pending_count"),
            "failed_count": snapshot.get("failed_count"),
            "dead_letter_count": snapshot.get("dead_letter_count"),
            "oldest_active_age_seconds": snapshot.get("oldest_active_age_seconds"),
            "last_run_at": normalize(snapshot.get("last_run_at")),
            "last_error": snapshot.get("last_error"),
        }
        return str(compact)
