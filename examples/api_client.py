"""Create a scout through the scour. API and print its brief. Run with --help for the options."""
import argparse
import http.cookiejar
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


class Client:
    def __init__(self, base):
        self.base = base.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(self.base + path, data=data, method=method,
                                         headers={"content-type": "application/json"} if data else {})
        try:
            with self.opener.open(request, timeout=30) as response:
                text = response.read().decode()
        except urllib.error.HTTPError as error:
            raise SystemExit(f"{method} {path} failed with HTTP {error.code}: {error.read().decode()[:300]}") from None
        return json.loads(text) if text and text[0] in "[{" else text


def sign_in(client, email, password, name):
    try:
        client.call("POST", "/api/v1/auth/login", {"email": email, "password": password})
    except SystemExit:
        client.call("POST", "/api/v1/auth/register", {"name": name, "email": email, "password": password})


def wait(client, run_id, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        run = client.call("GET", f"/api/v1/runs/{run_id}")
        if run["status"] in ("done", "failed", "cancelled", "needs_input"):
            return run
        time.sleep(2)
    raise SystemExit(f"Run {run_id} is still going after {seconds} s. Check it later with GET /api/v1/runs/{run_id}.")


def main():
    parser = argparse.ArgumentParser(description="Create a scout and print its brief.")
    parser.add_argument("--base", default="http://127.0.0.1:8504")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--name", default="API client")
    parser.add_argument("--role", required=True)
    parser.add_argument("--place", required=True, help="City to look up, for example Bengaluru")
    parser.add_argument("--answer", action="append", default=[], help="key=value for a question the run asks")
    parser.add_argument("--wait", type=int, default=300, help="Seconds to wait for the run")
    args = parser.parse_args()
    client = Client(args.base)
    sign_in(client, args.email, args.password, args.name)
    places = client.call("GET", "/api/v1/places?q=" + urllib.parse.quote(args.place))
    if not places:
        raise SystemExit(f"No place matches {args.place!r}. scour. covers India and the US.")
    place = places[0]
    created = client.call("POST", "/api/v1/scouts", {"role": args.role, "location_label": place["label"],
                                                     "place_id": place["id"]})
    print(f"Scout {created['scout']['id']}: {args.role} in {place['label']}. Run {created['run']['id']} started.")
    run = wait(client, created["run"]["id"], args.wait)
    answers = dict(item.split("=", 1) for item in args.answer)
    while run["status"] == "needs_input":
        pause = run["pause"]
        if pause["kind"] == "plan":
            print("Plan:", ", ".join(pause["plan"]["titles"]), f"over {pause['plan']['window_days']} days. Approving it.")
            client.call("POST", f"/api/v1/runs/{run['id']}/answers", {"pause_id": pause["id"]})
        else:
            missing = [key for key in pause["questions"] if key not in answers]
            if missing:
                for key in missing:
                    print(f"The run asks ({key}): {pause['questions'][key]}")
                raise SystemExit("Run again with --answer key=value for each question.")
            client.call("POST", f"/api/v1/runs/{run['id']}/answers",
                        {"pause_id": pause["id"], "answers": {key: answers[key] for key in pause["questions"]}})
        run = wait(client, run["id"], args.wait)
    if run["status"] != "done":
        raise SystemExit(f"Run ended as {run['status']}: {run.get('error_message')}")
    brief = client.call("GET", f"/api/v1/runs/{run['id']}/brief.json")["brief"]
    band = brief.get("pay_band")
    print(f"{brief['matched_postings']} ads from {brief['employers']} employers.")
    print(f"Hiring outlook: {brief['hiring_outlook']} ({brief['outlook_confidence']} confidence).")
    if band:
        period = band["interval"].split()[-1].lower()
        print(f"Pay band: {band['currency']} {band['lower']:,.0f} to {band['upper']:,.0f} a {period}, "
              f"from {band['count']} ads.")
    print("Top skills:", ", ".join(skill["label"] for skill in brief["skills"][:5]))
    print(f"Markdown: {args.base}/api/v1/runs/{run['id']}/brief.md")


if __name__ == "__main__":
    sys.exit(main())
