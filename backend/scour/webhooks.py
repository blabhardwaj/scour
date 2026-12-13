from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import hmac
import ipaddress
import json
import socket
import time
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from sqlalchemy import select

from scour.db.models import Brief, Run, Scout, Webhook

EVENTS = ("run.needs_input", "run.completed", "run.failed")
STATUS_EVENTS = {"needs_input": "run.needs_input", "done": "run.completed", "partial": "run.completed",
                 "failed": "run.failed"}
TOLERANCE = 300


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sign(secret, timestamp, body):
    return "sha256=" + hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def verify(secret, timestamp, body, signature, now=None):
    if abs((now or time.time()) - int(timestamp)) > TOLERANCE:
        return False
    return hmac.compare_digest(sign(secret, timestamp, body), signature)


def check_url(url, allow_private=False):
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("Use an http or https URL.")
    if parts.username or parts.password:
        raise ValueError("Leave user names and passwords out of the URL.")
    if allow_private:
        return url
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or 443)}
    except socket.gaierror:
        raise ValueError("That host name does not resolve.") from None
    if any(not ipaddress.ip_address(address.split("%")[0]).is_global for address in addresses):
        raise ValueError("Private and local addresses are not allowed.")
    return url


def payload(session, run, event):
    scout = session.get(Scout, run.scout_id)
    brief = ((session.get(Brief, run.id) or Brief(brief=None)).brief or {}).get("brief") or {}
    return {"id": str(uuid4()), "event": event, "created": stamp(),
            "run": {"id": run.id, "number": run.number, "status": run.status, "trigger": run.trigger,
                    "error_code": run.error_code, "error_message": run.error_message},
            "scout": {"id": scout.id, "role": scout.role, "location_label": scout.location_label},
            "summary": {"ads": brief.get("matched_postings"), "outlook": brief.get("hiring_outlook"),
                        "outlook_confidence": brief.get("outlook_confidence"), "pay_band": brief.get("pay_band")}
            if brief else None,
            "links": {"run": f"/api/v1/runs/{run.id}", "brief": f"/api/v1/runs/{run.id}/brief.json"}}


class Deliverer:
    def __init__(self, sessions, allow_private=False, delays=(0, 2, 8), client=None):
        self.sessions = sessions
        self.allow_private = allow_private
        self.delays = delays
        self.client = client or httpx.Client(timeout=5, follow_redirects=False)
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="scour-webhook")

    def run_changed(self, run_id, status):
        event = STATUS_EVENTS.get(status)
        if not event:
            return []
        with self.sessions() as session:
            run = session.get(Run, run_id)
            owner = session.get(Scout, run.scout_id).owner
            hooks = [hook for hook in session.scalars(select(Webhook).where(Webhook.owner == owner)).all()
                     if event in hook.events]
            body = json.dumps(payload(session, run, event)).encode() if hooks else b""
        return [self.pool.submit(self.deliver, hook.id, hook.url, hook.secret, event, body) for hook in hooks]

    def deliver(self, hook_id, url, secret, event, body):
        status, error = None, None
        for delay in self.delays:
            time.sleep(delay)
            try:
                check_url(url, self.allow_private)
                timestamp = str(int(time.time()))
                response = self.client.post(url, content=body, headers={
                    "content-type": "application/json", "user-agent": "scour-webhooks/1",
                    "x-scour-event": event, "x-scour-timestamp": timestamp,
                    "x-scour-signature": sign(secret, timestamp, body)})
                status, error = response.status_code, None if response.is_success else f"HTTP {response.status_code}"
                if response.is_success:
                    break
            except (httpx.HTTPError, ValueError) as failure:
                error = str(failure) or type(failure).__name__
        with self.sessions.begin() as session:
            hook = session.get(Webhook, hook_id)
            if hook:
                hook.last_sent, hook.last_status, hook.last_error = stamp(), status, error
        return status, error

    def shutdown(self):
        self.pool.shutdown(wait=False, cancel_futures=True)
