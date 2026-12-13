import json
import socket
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from scour.webhooks import check_url, sign, verify
from test_runs import offline_client, register, wait_for


class Receiver:
    def __init__(self, statuses=()):
        self.got, self.statuses = [], list(statuses)
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["content-length"]))
                receiver.got.append((dict(self.headers), body))
                self.send_response(receiver.statuses.pop(0) if receiver.statuses else 200)
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/hook"
        Thread(target=self.server.serve_forever, daemon=True).start()

    def events(self, count, seconds=10):
        deadline = time.monotonic() + seconds
        while len(self.got) < count and time.monotonic() < deadline:
            time.sleep(0.05)
        return self.got


def test_signatures_reject_tampering_wrong_secrets_and_old_timestamps():
    body, now = b'{"event":"run.completed"}', int(time.time())
    signature = sign("secret", str(now), body)
    assert verify("secret", str(now), body, signature)
    assert not verify("secret", str(now), body + b" ", signature)
    assert not verify("other", str(now), body, signature)
    assert not verify("secret", str(now - 301), body, sign("secret", str(now - 301), body))


def test_webhook_urls_block_private_addresses_unless_allowed(monkeypatch):
    def resolve(address):
        return lambda host, port: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, port))]
    with pytest.raises(ValueError, match="http or https"):
        check_url("ftp://example.test/hook")
    with pytest.raises(ValueError, match="passwords"):
        check_url("https://user:pass@example.test/hook")
    for address in ("10.0.0.5", "127.0.0.1", "169.254.169.254", "192.168.1.2"):
        monkeypatch.setattr(socket, "getaddrinfo", resolve(address))
        with pytest.raises(ValueError, match="Private"):
            check_url("https://example.test/hook")
    monkeypatch.setattr(socket, "getaddrinfo", resolve("93.184.216.34"))
    assert check_url("https://example.test/hook") == "https://example.test/hook"
    assert check_url("http://127.0.0.1:9/hook", allow_private=True)


def test_signed_events_arrive_for_completed_and_paused_runs(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUR_WEBHOOK_ALLOW_PRIVATE", "1")
    receiver = Receiver()
    with offline_client(tmp_path, monkeypatch) as client:
        register(client)
        created = client.post("/api/v1/webhooks", json={"url": receiver.url, "events": ["run.completed", "run.needs_input"]})
        assert created.status_code == 201
        hook = created.json()
        assert len(hook["secret"]) >= 32 and "secret" not in client.get("/api/v1/webhooks").json()[0]
        done = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        assert wait_for(client, done["id"])["status"] == "done"
        headers, body = receiver.events(1)[0]
        event = json.loads(body)
        assert headers["x-scour-event"] == "run.completed" and event["event"] == "run.completed"
        assert verify(hook["secret"], headers["x-scour-timestamp"], body, headers["x-scour-signature"])
        assert event["run"]["id"] == done["id"] and event["summary"]["ads"] >= 15
        assert event["links"]["brief"] == f"/api/v1/runs/{done['id']}/brief.json"
        paused = client.post("/api/v1/scouts", json={"role": "Engineer", "location_label": "Austin"}).json()["run"]
        wait_for(client, paused["id"])
        assert json.loads(receiver.events(2)[1][1])["event"] == "run.needs_input"
        listed = client.get("/api/v1/webhooks").json()[0]
        assert listed["last_status"] == 200 and listed["last_error"] is None
        assert client.delete(f"/api/v1/webhooks/{hook['id']}").status_code == 204
        again = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Pune"}).json()["run"]
        wait_for(client, again["id"])
        time.sleep(0.3)
        assert len(receiver.got) == 2


def test_failed_deliveries_are_retried_and_recorded(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUR_WEBHOOK_ALLOW_PRIVATE", "1")
    flaky, down = Receiver(statuses=[500, 200]), Receiver(statuses=[503, 503, 503])
    with offline_client(tmp_path, monkeypatch) as client:
        client.app.state.webhooks.delays = (0, 0, 0)
        register(client)
        assert client.post("/api/v1/webhooks", json={"url": "ftp://x.test/hook"}).status_code == 422
        for receiver in (flaky, down):
            client.post("/api/v1/webhooks", json={"url": receiver.url, "events": ["run.completed"]})
        run = client.post("/api/v1/scouts", json={"role": "Data analyst", "location_label": "Bengaluru"}).json()["run"]
        wait_for(client, run["id"])
        assert len(flaky.events(2)) == 2 and len(down.events(3)) == 3
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            hooks = {hook["url"]: hook for hook in client.get("/api/v1/webhooks").json()}
            if hooks[down.url]["last_sent"] and hooks[flaky.url]["last_sent"]:
                break
            time.sleep(0.05)
        assert hooks[flaky.url]["last_status"] == 200 and hooks[flaky.url]["last_error"] is None
        assert hooks[down.url]["last_status"] == 503 and hooks[down.url]["last_error"] == "HTTP 503"


def test_the_example_receiver_checks_signatures_the_same_way():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / "examples" / "webhook_receiver.py"
    spec = importlib.util.spec_from_file_location("webhook_receiver", path)
    example = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(example)
    body, now = b'{"event":"run.completed"}', str(int(time.time()))
    assert example.verify("s3cret", now, body, sign("s3cret", now, body))
    assert not example.verify("s3cret", now, body + b"x", sign("s3cret", now, body))
    assert not example.verify("s3cret", "not-a-number", body, sign("s3cret", now, body))
