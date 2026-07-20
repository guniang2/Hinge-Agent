import asyncio
from datetime import datetime

from app.application.services.session_event_outbox_service import SessionEventOutboxService


class FakeSessionRepository:
    def __init__(self, items):
        self.items = items
        self.published = []
        self.failed = []
        self.dead_letters = []

    async def get_unpublished_events(self, limit=100, now=None):
        return self.items[:limit]

    async def mark_event_published(self, session_id, event_id, redis_event_id):
        self.published.append((session_id, event_id, redis_event_id))

    async def mark_event_delivery_failed(self, session_id, event_id, error, next_retry_at=None):
        self.failed.append({
            "session_id": session_id,
            "event_id": event_id,
            "error": error,
            "next_retry_at": next_retry_at,
        })

    async def mark_event_dead_lettered(self, session_id, event_id, task_id, error, retry_count=None):
        self.dead_letters.append({
            "session_id": session_id,
            "event_id": event_id,
            "task_id": task_id,
            "error": error,
            "retry_count": retry_count,
        })

    async def get_outbox_stats(self, now=None):
        return {
            "active_count": len(self.items),
            "due_count": len(self.items),
            "pending_count": len(self.items),
            "failed_count": 0,
            "oldest_active_created_at": None,
            "dead_letter_count": len(self.dead_letters),
            "latest_dead_lettered_at": None,
        }


class FakeUnitOfWork:
    def __init__(self, session_repository):
        self.session = session_repository

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        return None


class SuccessQueue:
    async def put(self, message):
        return "redis-1"


class FailingQueue:
    async def put(self, message):
        raise RuntimeError("redis down")


def make_item(retry_count=0, task_id="task-1"):
    return {
        "session_id": "session-1",
        "event_id": "event-1",
        "task_id": task_id,
        "payload": {"type": "message", "id": "event-1"},
        "retry_count": retry_count,
        "created_at": datetime.now(),
        "next_retry_at": None,
    }


def test_relay_pending_events_marks_event_published():
    async def run():
        repository = FakeSessionRepository([make_item()])
        service = SessionEventOutboxService(
            uow_factory=lambda: FakeUnitOfWork(repository),
            queue_factory=lambda stream_name: SuccessQueue(),
        )

        count = await service.relay_pending_events()

        assert count == 1
        assert repository.published == [("session-1", "event-1", "redis-1")]
        assert repository.failed == []
        assert repository.dead_letters == []

    asyncio.run(run())


def test_relay_failure_schedules_exponential_backoff(monkeypatch):
    async def run():
        repository = FakeSessionRepository([make_item(retry_count=1)])
        service = SessionEventOutboxService(
            uow_factory=lambda: FakeUnitOfWork(repository),
            queue_factory=lambda stream_name: FailingQueue(),
        )
        monkeypatch.setattr(service._settings, "outbox_max_retries", 5)
        monkeypatch.setattr(service._settings, "outbox_retry_base_seconds", 2)
        monkeypatch.setattr(service._settings, "outbox_retry_max_seconds", 60)

        before = datetime.now()
        count = await service.relay_pending_events()
        after = datetime.now()

        assert count == 0
        assert repository.dead_letters == []
        assert len(repository.failed) == 1
        retry_at = repository.failed[0]["next_retry_at"]
        assert 3 <= (retry_at - before).total_seconds() <= 5
        assert retry_at > after

    asyncio.run(run())


def test_relay_failure_moves_to_dead_letter_after_max_retries(monkeypatch):
    async def run():
        repository = FakeSessionRepository([make_item(retry_count=4)])
        service = SessionEventOutboxService(
            uow_factory=lambda: FakeUnitOfWork(repository),
            queue_factory=lambda stream_name: FailingQueue(),
        )
        monkeypatch.setattr(service._settings, "outbox_max_retries", 5)

        count = await service.relay_pending_events()

        assert count == 0
        assert repository.failed == []
        assert repository.dead_letters == [{
            "session_id": "session-1",
            "event_id": "event-1",
            "task_id": "task-1",
            "error": "redis down",
            "retry_count": 5,
        }]

    asyncio.run(run())
