import threading

import app.main as producer


def test_start_job_schedules_from_a_sync_context(monkeypatch):
    finished = threading.Event()

    async def fake_run_job(job):
        assert job["kind"] == "full_production"
        finished.set()

    monkeypatch.setattr(producer, "run_job", fake_run_job)

    job = producer.start_job("scheduler-smoke", "full_production")

    assert job["status"] == "queued"
    assert finished.wait(timeout=5)
