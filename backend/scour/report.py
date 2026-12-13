import os
import threading
import traceback

import httpx


def keepsake_target():
    url, token = os.getenv("KEEPSAKE_URL", "").strip(), os.getenv("KEEPSAKE_HOOK_TOKEN", "").strip()
    return (url.rstrip("/"), token) if url and token else None


def send(target, log, source):
    url, token = target
    try:
        httpx.post(f"{url}/api/hooks/generic", headers={"x-keepsake-token": token}, timeout=10, json={
            "log": log[:20000], "environment": os.getenv("SCOUR_ENVIRONMENT") or "development",
            "source": source, "reportedBy": "scour"})
    except httpx.HTTPError:
        pass


def report_error(summary, error=None, source="scour", background=True):
    target = keepsake_target()
    if target is None:
        return False
    log = summary + ("\n" + "".join(traceback.format_exception(error)) if error else "")
    if background:
        threading.Thread(target=send, args=(target, log, source), daemon=True).start()
    else:
        send(target, log, source)
    return True
