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



def test_job_updates_keep_ordered_step_events(tmp_path, monkeypatch):
    import asyncio
    import time
    import app.main as producer

    monkeypatch.setattr(producer, "STATE", tmp_path / "state")
    job = {"id": "activity-test", "status": "queued", "progress": 0, "stage": "Queued", "logs": []}

    async def run_check():
        return await producer.run_observed(
            job, "Screenplay & storyboard", 12, "Writing episode screenplay",
            lambda: time.sleep(0.06) or "finished",
            wait_hint="Remote model response is pending.", heartbeat_seconds=0.01,
        )

    result = asyncio.run(run_check())
    messages = [entry["message"] for entry in job["logs"]]
    assert result == "finished"
    assert messages[0].startswith("STARTED")
    assert any(message.startswith("STILL WORKING") for message in messages)
    assert job["logs"][-1]["stage"] == "Screenplay & storyboard"
