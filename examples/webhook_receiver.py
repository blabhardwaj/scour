"""Receive scour. webhooks and check their signatures. Usage: SCOUR_WEBHOOK_SECRET=... python webhook_receiver.py 8600"""
import hashlib
import hmac
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

TOLERANCE = 300


def verify(secret, timestamp, body, signature, now=None):
    if not timestamp.isdigit() or abs((now or time.time()) - int(timestamp)) > TOLERANCE:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("content-length", 0)))
        ok = verify(os.environ["SCOUR_WEBHOOK_SECRET"], self.headers.get("x-scour-timestamp", ""), body,
                    self.headers.get("x-scour-signature", ""))
        self.send_response(204 if ok else 401)
        self.end_headers()
        if not ok:
            print("Rejected a request with a bad signature.", flush=True)
            return
        event = json.loads(body)
        summary = event.get("summary") or {}
        print(f"Verified {event['event']}: {event['scout']['role']} in {event['scout']['location_label']}, "
              f"run {event['run']['number']} {event['run']['status']}, ads {summary.get('ads')}, "
              f"outlook {summary.get('outlook')}", flush=True)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8600
    print(f"Listening on http://127.0.0.1:{port}/", flush=True)
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
