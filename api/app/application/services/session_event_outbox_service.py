import asyncio
import json
import logging
from contextlib import suppress
from datetime import datetime, timedelta
from typing import Any, Callable

from app.domain.repositories.uow import IUnitOfWork
from app.infrastructure.external.message_queue.redis_stream_message_queue import RedisStreamMessageQueue
from core.config import get_settings

logger = logging.getLogger(__name__)


class SessionEventOutboxService:
    """Republish pending session events from PostgreSQL to Redis Stream."""

    def __init__(
            self,
            uow_factory: Callable[[], IUnitOfWork],
            queue_factory: Callable[[str], RedisStreamMessageQueue] = RedisStreamMessageQueue,
    ) -> None:
        self._uow_factory = uow_factory
        self._queue_factory = queue_factory
        self._settings = get_settings()
        self._worker_task: asyncio.Task | None = None
        self._stop_event: asyncio.Event | None = None
        self._worker_started_at: datetime | None = None
        self._last_run_at: datetime | None = None
        self._last_error: str | None = None
        self._last_relayed_count = 0
        self._last_alert_at: datetime | None = None

    def start_worker(self) -> None:
        """Start the long-running outbox relay worker."""
        if not self._settings.outbox_worker_enabled:
            logger.info("Session event outbox worker已禁用")
            return
        if self.is_worker_running:
            return

        self._stop_event = asyncio.Event()
        self._worker_started_at = datetime.now()
        self._worker_task = asyncio.create_task(
            self._worker_loop(),
            name="session-event-outbox-worker",
        )
        logger.info("Session event outbox worker已启动")

    async def stop_worker(self) -> None:
        """Stop the long-running outbox relay worker."""
        if not self._worker_task:
            return

        if self._stop_event:
            self._stop_event.set()

        try:
            await asyncio.wait_for(self._worker_task, timeout=10)
        except asyncio.TimeoutError:
            logger.warning("Session event outbox worker关闭超时，执行取消")
            self._worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._worker_task
        finally:
            self._worker_task = None
            self._stop_event = None
            logger.info("Session event outbox worker已停止")

    @property
    def is_worker_running(self) -> bool:
        """Whether the background worker task is alive."""
        return self._worker_task is not None and not self._worker_task.done()

    async def relay_pending_events(self, limit: int | None = None) -> int:
        """Relay due outbox events once and return success count."""
        batch_size = limit or self._settings.outbox_worker_batch_size
        uow = self._uow_factory()
        async with uow:
            items = await uow.session.get_unpublished_events(
                limit=batch_size,
                now=datetime.now(),
            )

        published_count = 0
        for item in items:
            if await self._relay_one(item):
                published_count += 1

        if published_count:
            logger.warning(f"Session event outbox补偿投递成功: {published_count}")
        self._last_relayed_count = published_count
        return published_count

    async def get_monitoring_snapshot(self) -> dict[str, Any]:
        """Return a compact monitoring snapshot for health checks and alerts."""
        now = datetime.now()
        uow = self._uow_factory()
        async with uow:
            stats = await uow.session.get_outbox_stats(now=now)

        oldest_active_created_at = stats.get("oldest_active_created_at")
        oldest_active_age_seconds = None
        if oldest_active_created_at is not None:
            oldest_active_age_seconds = max(0, int((now - oldest_active_created_at).total_seconds()))

        return {
            **stats,
            "oldest_active_age_seconds": oldest_active_age_seconds,
            "worker_enabled": self._settings.outbox_worker_enabled,
            "worker_running": self.is_worker_running,
            "worker_started_at": self._worker_started_at,
            "last_run_at": self._last_run_at,
            "last_error": self._last_error,
            "last_relayed_count": self._last_relayed_count,
            "max_retries": self._settings.outbox_max_retries,
        }

    async def _worker_loop(self) -> None:
        """Continuously relay outbox events until shutdown."""
        assert self._stop_event is not None
        while not self._stop_event.is_set():
            try:
                self._last_run_at = datetime.now()
                await self.relay_pending_events(limit=self._settings.outbox_worker_batch_size)
                await self._emit_monitoring_alert_if_needed()
                self._last_error = None
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._last_error = str(e)
                logger.exception(f"Session event outbox worker执行失败: {str(e)}")

            try:
                await asyncio.wait_for(
                    self._stop_event.wait(),
                    timeout=max(1, self._settings.outbox_worker_poll_interval_seconds),
                )
            except asyncio.TimeoutError:
                continue

    async def _relay_one(self, item: dict[str, Any]) -> bool:
        session_id = item["session_id"]
        event_id = item["event_id"]
        task_id = item.get("task_id")
        if not task_id:
            await self._handle_delivery_failure(item, "会话缺少task_id，无法定位Redis output stream")
            return False

        try:
            queue = self._queue_factory(f"task:output:{task_id}")
            redis_event_id = await queue.put(json.dumps(item["payload"], ensure_ascii=False))
            uow = self._uow_factory()
            async with uow:
                await uow.session.mark_event_published(session_id, event_id, redis_event_id)
            return True
        except Exception as e:
            await self._handle_delivery_failure(item, str(e))
            return False

    async def _handle_delivery_failure(self, item: dict[str, Any], error: str) -> None:
        session_id = item["session_id"]
        event_id = item["event_id"]
        task_id = item.get("task_id")
        retry_count = int(item.get("retry_count") or 0) + 1
        max_retries = max(0, self._settings.outbox_max_retries)

        try:
            uow = self._uow_factory()
            async with uow:
                if retry_count >= max_retries:
                    await uow.session.mark_event_dead_lettered(
                        session_id=session_id,
                        event_id=event_id,
                        task_id=task_id,
                        error=error,
                        retry_count=retry_count,
                    )
                    logger.error(
                        "Session event outbox进入死信表: "
                        f"session_id={session_id}, event_id={event_id}, retry_count={retry_count}, error={error}"
                    )
                else:
                    next_retry_at = self._calculate_next_retry_at(retry_count)
                    await uow.session.mark_event_delivery_failed(
                        session_id=session_id,
                        event_id=event_id,
                        error=error,
                        next_retry_at=next_retry_at,
                    )
                    logger.warning(
                        "Session event outbox投递失败，已安排退避重试: "
                        f"session_id={session_id}, event_id={event_id}, retry_count={retry_count}, "
                        f"next_retry_at={next_retry_at.isoformat()}, error={error}"
                    )
        except Exception as mark_error:
            logger.warning(f"标记session event outbox失败状态失败: {mark_error}")

    def _calculate_next_retry_at(self, retry_count: int) -> datetime:
        base_seconds = max(1, self._settings.outbox_retry_base_seconds)
        max_seconds = max(base_seconds, self._settings.outbox_retry_max_seconds)
        delay_seconds = min(max_seconds, base_seconds * (2 ** max(0, retry_count - 1)))
        return datetime.now() + timedelta(seconds=delay_seconds)

    async def _emit_monitoring_alert_if_needed(self) -> None:
        snapshot = await self.get_monitoring_snapshot()
        problems = self._build_alert_problems(snapshot)
        if not problems:
            return

        now = datetime.now()
        min_interval = max(1, self._settings.outbox_alert_log_interval_seconds)
        if self._last_alert_at and (now - self._last_alert_at).total_seconds() < min_interval:
            return

        self._last_alert_at = now
        logger.error(f"Session event outbox监控告警: {'; '.join(problems)}")

    def _build_alert_problems(self, snapshot: dict[str, Any]) -> list[str]:
        problems: list[str] = []
        active_count = int(snapshot.get("active_count") or 0)
        dead_letter_count = int(snapshot.get("dead_letter_count") or 0)
        oldest_age = snapshot.get("oldest_active_age_seconds")

        if (
                self._settings.outbox_worker_enabled
                and not snapshot.get("worker_running")
        ):
            problems.append("worker未运行")
        if active_count > self._settings.outbox_pending_alert_threshold:
            problems.append(
                f"待投递事件积压{active_count}条，超过阈值{self._settings.outbox_pending_alert_threshold}"
            )
        if oldest_age is not None and oldest_age > self._settings.outbox_oldest_pending_alert_seconds:
            problems.append(
                f"最老待投递事件等待{oldest_age}秒，超过阈值{self._settings.outbox_oldest_pending_alert_seconds}秒"
            )
        if dead_letter_count > self._settings.outbox_dead_letter_alert_threshold:
            problems.append(
                f"死信事件{dead_letter_count}条，超过阈值{self._settings.outbox_dead_letter_alert_threshold}"
            )
        return problems
