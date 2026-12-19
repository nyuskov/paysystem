import asyncio

from workers import webhook_worker


async def test_webhook_worker_loop_processes_and_exits(monkeypatch):
    calls = {"count": 0}

    async def fake_process(session):
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("temporary failure")
        return 1

    monkeypatch.setattr(webhook_worker, "process_pending_deliveries", fake_process)

    stop_event = asyncio.Event()

    async def stopper():
        await asyncio.sleep(0.05)
        stop_event.set()

    stopper_task = asyncio.create_task(stopper())
    await webhook_worker.webhook_worker_loop(stop_event)
    await stopper_task

    assert calls["count"] >= 1
