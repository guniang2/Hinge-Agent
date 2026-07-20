import asyncio

from app.infrastructure.external.health_checker.outbox_health_checker import OutboxHealthChecker


class FakeOutboxService:
    def __init__(self, snapshot):
        self.snapshot = snapshot

    async def get_monitoring_snapshot(self):
        return self.snapshot


def test_outbox_health_checker_reports_dead_letters(monkeypatch):
    async def run():
        snapshot = {
            "worker_running": True,
            "active_count": 0,
            "due_count": 0,
            "pending_count": 0,
            "failed_count": 0,
            "dead_letter_count": 1,
            "oldest_active_age_seconds": None,
            "last_run_at": None,
            "last_error": None,
        }
        checker = OutboxHealthChecker(FakeOutboxService(snapshot))
        monkeypatch.setattr(checker._settings, "outbox_worker_enabled", True)
        monkeypatch.setattr(checker._settings, "outbox_dead_letter_alert_threshold", 0)

        status = await checker.check()

        assert status.service == "outbox"
        assert status.status == "error"
        assert "死信事件1条" in status.details

    asyncio.run(run())


def test_outbox_health_checker_reports_ok(monkeypatch):
    async def run():
        snapshot = {
            "worker_running": True,
            "active_count": 0,
            "due_count": 0,
            "pending_count": 0,
            "failed_count": 0,
            "dead_letter_count": 0,
            "oldest_active_age_seconds": None,
            "last_run_at": None,
            "last_error": None,
        }
        checker = OutboxHealthChecker(FakeOutboxService(snapshot))
        monkeypatch.setattr(checker._settings, "outbox_worker_enabled", True)
        monkeypatch.setattr(checker._settings, "outbox_dead_letter_alert_threshold", 0)

        status = await checker.check()

        assert status.service == "outbox"
        assert status.status == "ok"

    asyncio.run(run())
