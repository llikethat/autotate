from autotate_worker.app import app, ping


def test_ping_task_is_registered_and_runs() -> None:
    assert "autotate.ping" in app.tasks
    assert ping.apply().get() == "pong"
