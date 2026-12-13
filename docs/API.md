# scour. API

Everything the dashboard does goes through this API, so another program can do the same. All routes are under `/api/v1`. Bodies are JSON. The live list of routes and fields is at `/docs` on a running server (for example http://127.0.0.1:8504/docs).

## 1. Sign in

The API uses a session cookie called `scour_session`. Register once, then log in. Keep the cookie and send it with every call: a `requests.Session`, `curl -c/-b` or a cookie jar does this for you.

```bash
curl -c jar -H "content-type: application/json" \
  -d '{"name":"Dashboard","email":"bot@example.com","password":"a long password"}' \
  http://127.0.0.1:8504/api/v1/auth/register

curl -c jar -H "content-type: application/json" \
  -d '{"email":"bot@example.com","password":"a long password"}' \
  http://127.0.0.1:8504/api/v1/auth/login
```

A call without a valid cookie gets `401`. Another user's scout or run gets `404`, never `403`, so ids don't leak.

## 2. Ask a hiring question

A scout is a saved question: a role in a place. Look the place up first so the search knows exactly where you mean. scour. covers India and the US.

```bash
curl -b jar "http://127.0.0.1:8504/api/v1/places?q=Bengaluru"
# [{"id":"1277333","label":"Bengaluru, Karnataka, India", ...}]

curl -b jar -H "content-type: application/json" \
  -d '{"role":"Data analyst","location_label":"Bengaluru, Karnataka, India","place_id":"1277333"}' \
  http://127.0.0.1:8504/api/v1/scouts
# {"scout": {"id": "..."}, "run": {"id": "...", "status": "queued"}}
```

Optional fields on a scout: `seniority` (`entry`, `mid`, `senior`, `lead`), `work_mode` (`onsite`, `hybrid`, `remote`), `currency` (`INR`, `USD`), `schedule` (`weekly` or `null`), and `run` (`false` saves the scout without running it). A `place_id` whose label does not match `location_label` gets `422`.

## 3. Follow the run

`GET /api/v1/runs/{id}` returns the run with its `status`:

| Status | Meaning | What to do |
|---|---|---|
| `queued`, `running` | Working | Poll every few seconds, or stream `GET /runs/{id}/events` (server-sent events) |
| `needs_input` | Paused for you | Read `pause` and answer it (below) |
| `done` | Brief ready | Fetch it (step 4) |
| `failed` | Stopped | `error_code` and `error_message` say why |
| `cancelled` | Stopped by you | `POST /runs/{id}/cancel` does this |

**Answering a pause.** There are two kinds.

- `"kind": "clarify"`: the request was too vague, for example "Engineer, Texas". `pause.questions` maps a key to a question. Answer every key:
  ```json
  {"pause_id": "<pause.id>", "answers": {"role": "Civil engineer", "location": "Austin, Texas, United States"}, "place_id": "4671654"}
  ```
- `"kind": "plan"`: shown only if the user turned on plan review in Settings. `pause.plan` has the titles and window. Approve it as is with `{"pause_id": "<pause.id>"}`, or send `"titles": [...]` (up to 6) to change them.

Send the answer to `POST /api/v1/runs/{id}/answers`. The run goes back to `queued`.

## 4. Read the brief

| Route | What you get |
|---|---|
| `GET /runs/{id}/brief.json` | The brief and every claim behind it, with `schema_version` |
| `GET /runs/{id}/brief.md` | The same brief as Markdown |
| `GET /runs/{id}` | The run, the brief, `claims` (each number with its formula, counts, confidence and ad ids), `suggestions` and `changes` (against the last run) |
| `GET /runs/{id}/postings?fate=kept` | The ads, and what happened to each one (`kept`, `too_old`, `duplicate`, ...) |
| `GET /runs/{id}/steps` | The trace: every step, who decided it (model, rule, you) and why |

The brief's main fields: `matched_postings`, `employers`, `recent_7_days`, `recommended_title`, `skills`, `pay_band` (`currency`, `interval`, `lower`, `median`, `upper`, `count`), `pay_reported`, `hiring_outlook` (always `Favourable`, `Competitive` or `Hard to fill`), `outlook_confidence`, `summary` and `notes`. Every number comes from the ads; the model's summary is kept only if each number in it matches a computed fact.

## 5. More runs, comparisons and lists

| Route | Use |
|---|---|
| `POST /scouts/{id}/runs` | Run again. Optional body: `titles`, `window_days` (7 to 90), `web_search` |
| `GET /scouts`, `GET /scouts/{id}` | Your scouts with their latest result, or one scout with all its runs |
| `PATCH /scouts/{id}` | Edit the role, place, schedule or `archived` |
| `GET /runs?status=done&limit=50` | Every run across your scouts, with tokens and web searches used |
| `GET /runs/compare?a={run}&b={run}` | Two runs side by side, claim by claim |
| `GET /inbox` | Runs waiting for an answer |
| `GET /health/sources` | Source health, web searches left this month, model tokens today |

## 6. Webhooks

Instead of polling, register a URL:

```bash
curl -b jar -H "content-type: application/json" \
  -d '{"url":"https://example.com/scour-hook","events":["run.completed","run.needs_input","run.failed"]}' \
  http://127.0.0.1:8504/api/v1/webhooks
# {"id": "...", "secret": "...", ...}   the secret is shown only here
```

Each event is a `POST` with a JSON body (`event`, `run`, `scout`, `summary`, `links`) and three headers: `x-scour-event`, `x-scour-timestamp` and `x-scour-signature`. Check the signature before you trust the body:

```python
expected = "sha256=" + hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()
ok = hmac.compare_digest(expected, signature) and abs(time.time() - int(timestamp)) <= 300
```

A delivery that fails is tried 3 times. `GET /webhooks` shows the last result, and `DELETE /webhooks/{id}` removes one. You can have up to 10. URLs on private or local addresses are refused unless the server sets `SCOUR_WEBHOOK_ALLOW_PRIVATE=1`.

## 7. Examples

- [examples/api_client.py](../examples/api_client.py) signs in, creates a scout, answers pauses and prints the brief. It uses only the Python standard library.
  ```bash
  python examples/api_client.py --email bot@example.com --password "a long password" \
    --role "Data analyst" --place Bengaluru
  ```
  For a vague request, pass the answers: `--role Engineer --place Texas --answer role="Civil engineer" --answer location="Austin, Texas, United States"`.
- [examples/webhook_receiver.py](../examples/webhook_receiver.py) receives webhooks and checks their signatures.

## 8. Limits

- Web search (Google Jobs through SerpApi) has 250 searches a month on the free plan. scour. stops at 240, uses at most 6 per run, and scheduled runs keep 40 back. When none are left, runs use employer boards only and the brief says so.
- An archived scout can't run: restore it first (`PATCH` with `"archived": false`), or you get `409`.
- Errors come back as `{"detail": "..."}` with a plain message.
