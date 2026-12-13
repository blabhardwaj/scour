import importlib.util
import socket
import sys
import time
from pathlib import Path
from threading import Thread
from types import SimpleNamespace

import uvicorn

from scour.webhooks import sign
from test_runs import offline_client

EXAMPLES = Path(__file__).resolve().parents[2] / "examples"


def load(name):
    spec = importlib.util.spec_from_file_location(name, EXAMPLES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_example_client_creates_a_scout_and_prints_the_brief(tmp_path, monkeypatch, capsys):
    with offline_client(tmp_path, monkeypatch) as client:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(client.app, host="127.0.0.1", port=port, log_level="error", lifespan="off"))
        Thread(target=server.run, daemon=True).start()
        while not server.started:
            time.sleep(0.02)
        example = load("api_client")
        monkeypatch.setattr(example, "time", SimpleNamespace(sleep=lambda seconds: time.sleep(0.05), monotonic=time.monotonic))
        base = ["api_client.py", "--base", f"http://127.0.0.1:{port}", "--email", "bot@example.test",
                "--password", "a long password"]
        monkeypatch.setattr(sys, "argv", base + ["--role", "Data analyst", "--place", "Bengaluru"])
        example.main()
        out = capsys.readouterr().out
        assert "Data analyst in Bengaluru, Karnataka, India" in out and "Hiring outlook:" in out and "Pay band: INR" in out
        monkeypatch.setattr(sys, "argv", base + ["--role", "Engineer", "--place", "Texas", "--answer", "role=Civil engineer",
                                                 "--answer", "location=Austin, Texas, United States"])
        example.main()
        assert "Pay band: USD" in capsys.readouterr().out
        server.should_exit = True


def test_the_example_receiver_checks_signatures_the_same_way():
    example = load("webhook_receiver")
    body, now = b'{"event":"run.completed"}', str(int(time.time()))
    assert example.verify("s3cret", now, body, sign("s3cret", now, body))
    assert not example.verify("s3cret", now, body + b"x", sign("s3cret", now, body))
    assert not example.verify("s3cret", "not-a-number", body, sign("s3cret", now, body))
