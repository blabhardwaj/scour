<p align="center">
  <img src="web/public/favicon.svg" width="72" alt="scour. logo">
</p>

<h1 align="center">scour.</h1>

<p align="center"><i>How hard is this role to hire for, and what does the evidence say?</i></p>

---

## 1. About scour.

Before a hiring campaign starts, someone has to answer the same questions for every role: how many employers are hiring for it, what they pay, which skills they ask for and how hard it will be to fill. Today that takes hours by hand and is rarely backed by evidence anyone can check.

scour. is a hiring market research agent. I give it a role and a place, for example "Data analyst, Bengaluru". It asks me if something is unclear, plans a search, collects real job ads and writes a short market brief. Every number in the brief links back to the job ads it came from.

It's built with LangGraph and LangChain. The model makes the real decisions: which job titles to search, which tools to call and how to widen a search that found too little. Plain Python checks each of those decisions, computes every number and keeps a record of every step, so a run can be traced afterwards.

## 2. Features

| You do this | You get this |
|---|---|
| Type a role and pick a city | A run starts. The model plans title variants, a date window and whether to use web search |
| Give a vague request, like "Engineer, Texas" | The run pauses and asks 1 to 3 questions. Answer them and it resumes where it stopped |
| Turn on plan review in Settings | Each run also pauses after planning, so you can approve the titles and window before any search |
| Wait for the run | It searches employer job boards and Google Jobs. If it finds too few ads, it widens the search at most twice and says so in the brief |
| Open the brief | Demand, top employers, pay band (median and middle 50%), share of ads with pay, top skills, job board mix and one hiring outlook: Favourable, Competitive or Hard to fill |
| Check any number | Each number is a claim with its formula and the ads behind it |
| Look at the run's history | Every step is recorded with who decided it (model, rule or you), why, and what went in and out |
| Run the same role again | A "what changed" strip: ads, median pay, outlook and top skills against the last run, plus a trend in History |
| Compare two runs | Two briefs side by side, such as Bengaluru against Pune, with a warning when pay currency, window or role differ |
| Turn on "Run weekly" for a role | A run starts every 7 days. Scheduled runs keep 40 web searches back for runs you start yourself, and run on employer boards only when fewer are left |
| Check Sources | Board health per provider, web searches left this month, model tokens today and failed runs |
| Download the brief | JSON and Markdown |

**What it doesn't do yet (known limitations)**

| Limit | What I'd do next |
|---|---|
| Ads come from 59 employer boards (17 Ashby, 37 Greenhouse, 5 Lever) and Google Jobs. Counts are the ads found, not every vacancy in the market and not how many candidates there are | More sources whose terms allow this use |
| LinkedIn, Indeed and Naukri ads come only through Google Jobs on SerpApi. The free plan gives 250 searches a month. scour. stops at 240 and uses at most 6 per run | A paid plan, if the project ever needs one |
| Counts and pay use every relevant ad, but the model reads at most 48 ads per run for skills (4 batches of 12, in parallel). With 200 ads the skill counts come from a sample, and the brief says so | Raise the cap with a cheaper model for skill reading |
| No long-term memory yet. Preferences like currency aren't remembered across runs through a LangGraph `Store` | Add a `Store` for per-user defaults |
| Places cover India and the United States only, from bundled GeoNames data | Add more countries |
| It runs as one local process on SQLite and isn't deployed | Private hosting with secure cookies |

## 3. How the agent works

![The roles overview](docs/images/overview.png)

The whole run is one LangGraph `StateGraph`:

```mermaid
flowchart TD
  start([start]) --> assess
  assess -- unclear --> clarify
  clarify -- "pause: 1 to 3 questions, resume with answers" --> assess
  assess -- "still unclear after 2 rounds" --> stop([stop: edit the request])
  assess -- clear --> plan
  plan --> review
  review -- "pause if plan review is on" --> agent
  agent --> tools
  tools -- enough ads --> select
  tools -- "too few, at most 2 times" --> broaden
  broaden --> agent
  select -- "Send, one batch of 12 ads each" --> skills
  select -- "no ad text to read" --> write_brief
  skills --> write_brief
  write_brief --> brief([market brief])
```

| Node | Who decides | What it does |
|---|---|---|
| `assess` | Rules, then the model | Resolves the place, then checks the role and the place. A word like "Engineer" or a whole state like "Texas" needs a question |
| `clarify` | You | Pauses with `interrupt()`. The answers come back with `Command(resume=...)` on the same thread |
| `plan` | Model | Drafts title variants, the date window (7 to 90 days), target and minimum ad counts, and whether to use web search |
| `review` | You, if plan review is on | A second `interrupt()`. You approve the plan before anything is fetched |
| `agent` | Model | The two search tools are `@tool` functions bound to the model with `bind_tools`. The model makes 2 to 4 tool calls for this round. Groq's model returns one call per reply, so the node asks again (up to 4 times), telling the model each earlier call is queued, until it stops calling. Code checks each call: approved titles only, the window limit, the web search budget. Rejected calls are logged. If the model fails, rule-based calls are used and marked as fallback |
| `tools` | Code | Runs the calls in parallel, removes duplicate ads and records what each call added |
| `enough?` | Rule | A conditional edge: enough relevant ads go on, too few go to `broaden`, at most twice |
| `broaden` | Model | Picks one way to widen: a longer window, more titles, or turning on web search. The place and the role never change silently, and every widening goes into the brief's notes |
| `select` | Rule | Records the fate of every ad (kept, wrong title, wrong place, too old and so on) and splits ad text into batches |
| `skills` | Model | Runs once per batch through the `Send` API. Each skill must be found in the ad it's credited to. A failed batch falls back to keyword matching |
| `write_brief` | Code, then model | Python computes every number. The model writes the 2 to 4 sentence summary, citing claim keys. The summary is kept only if every number in it is one of the computed facts. Otherwise a template is used and the reason is recorded |

**State.** The state is a typed `TypedDict` (`Scout` in [graph.py](backend/scour/agent/graph.py)). The main fields are `request` (role, place, seniority, work mode, currency), `questions` and `question_history` for the pause, `plan` and `approved_plan`, `round` and `broadened` for the retry loop, `calls` and `postings` (reducers that add up across rounds), `selected` and `analysed`, `batches` (filled by the parallel `skills` nodes) and `result`. A SQLite checkpointer stores each thread, so a paused run resumes on the same thread, even after a server restart.

**Numbers.** The agent never makes up a number. Demand, pay and skill counts are computed in Python from the ads. Confidence follows fixed thresholds: High needs at least 30 ads and 80% coverage, Medium at least 10 ads and 50% coverage, anything less is Low. The pay band needs at least 5 comparable ads in one currency and period. With fewer, the brief says "Too few published" and lists the values it did find. The outlook is always exactly one of Favourable, Competitive or Hard to fill, with a one-line reason and a confidence tag.

**Failures.** Job board errors, timeouts and SerpApi rate limits are recorded per source and the run carries on with what it has. A model answer that doesn't match its Pydantic schema is rejected and the step falls back to rules, and the trace says so. Internal run errors are also sent to my bug tracker when `KEEPSAKE_URL` and `KEEPSAKE_HOOK_TOKEN` are set.

## 4. Technologies used

| Part | What I used | Why |
|---|---|---|
| Agent | LangGraph, LangChain, langchain-groq | The graph, the two pauses, the `Send` batches and the checkpointer |
| Model | Groq, `openai/gpt-oss-120b` by default | Free tier, fast, and supports strict JSON schema output |
| Job data | Ashby, Greenhouse and Lever public job boards, and Google Jobs through SerpApi | The boards need no key. SerpApi is the only allowed route to LinkedIn, Indeed and Naukri ads. No site is scraped |
| API | FastAPI, Pydantic, SQLAlchemy 2, Alembic, SQLite | Typed routes and responses. Runs happen in a background worker and stream progress over server-sent events |
| Dashboard | React 19, TypeScript (strict), Vite, Tailwind CSS 4, TanStack Query, React Router | API types are generated from the OpenAPI schema, so the frontend can't drift from the backend |
| Places | GeoNames, bundled ([attribution](backend/scour/data/README.md)) | Place suggestions with no key and no network call |
| Tests | pytest with a fake model and fake job boards; Playwright for two browser flows in offline mode | No test calls a real API |

## 5. Setup

You need Python 3.12, [uv](https://docs.astral.sh/uv/), Node.js 22 or newer, and a [Groq API key](https://console.groq.com/keys). A [SerpApi key](https://serpapi.com/) is optional; without it, scour. searches only the employer boards.

```bash
git clone https://github.com/blabhardwaj/scour.git
cd scour
uv venv --python 3.12 .venv
uv pip install -r requirements.txt -e backend
cp .env.example .env
cd web && npm install && npm run build && cd ..
```

`requirements.txt` pins every package, with markers for the few that differ by platform. It is generated from `backend/pyproject.toml` with `uv pip compile backend/pyproject.toml --extra dev --universal -o requirements.txt`. Plain pip works too: `pip install -r requirements.txt -e backend`.

The commands below use `python` from the virtual environment. Activate it first: `source .venv/bin/activate` on macOS or Linux, `.venv\Scripts\activate` on Windows.

Then fill in `.env`:

| Setting | Meaning |
|---|---|
| `GROQ_API_KEY` | Your Groq key. Needed to run research, unless fake mode is on |
| `GROQ_MODEL` | Any Groq model with strict JSON schema output. Default `openai/gpt-oss-120b` |
| `SERPAPI_API_KEY` | Optional. Turns on the Google Jobs tool |
| `SCOUR_FAKE_SOURCES` | `1` runs everything offline with fake job ads and a scripted model. Every brief made this way is demo data |
| `KEEPSAKE_URL`, `KEEPSAKE_HOOK_TOKEN` | Optional. Sends internal run errors to a keepsake team |
| `SCOUR_DATA_DIR` | Optional. Where the SQLite files go. Default `.local/` |
| `SCOUR_WEBHOOK_ALLOW_PRIVATE` | Optional. `1` lets webhooks call local or private addresses, for trying the example receiver on your own machine |
| `SCOUR_SCHEDULE_SECONDS` | Optional. How often the weekly-run check runs. Default `600`; `0` turns scheduled runs off |
| `SCOUR_SECURE_COOKIE` | `1` marks the session cookie as HTTPS only. Use it behind HTTPS |

Keys stay in `.env`, which is ignored by Git. `.env.example` has no secrets.

## 6. Run it

```bash
python -m uvicorn scour.api.main:app --host 127.0.0.1 --port 8504
```

Open http://127.0.0.1:8504 and create an account (the password needs 12 or more characters). Then try the two paths from the assessment:

1. **A clear request.** Type `Data analyst`, type `Beng` in the city box, pick **Bengaluru, Karnataka, India** and press **Run**. It goes straight through.
2. **A vague request.** Type `Engineer` and `Texas` without picking a suggestion, and press **Run**. The run pauses and asks which kind of engineer and which city. Answer `Software engineer`, pick **Austin, Texas, United States** and press **Answer and run**.

To try it with no keys and no network calls, start it with `SCOUR_FAKE_SOURCES=1`.

| Command | What it does |
|---|---|
| `cd backend && python -m pytest -q` | Runs the backend tests |
| `cd web && npm run dev` | Starts the dashboard with hot reload on port 5180, sending `/api` to port 8504 |
| `cd web && npm run build` | Type checks and builds the dashboard into `web/dist`, which FastAPI serves |
| `cd web && npm run e2e` | Runs the two browser flows against an offline server on port 8517 with a fresh data folder. Run `npm run build` first, and the first time also `npx playwright install chromium` |
| `cd web && npm run api-types` | Regenerates the TypeScript API types from the running server |
| `python -m scour.probe boards` | Checks the job boards. `web` checks SerpApi and `groq` checks the model. It prints no keys |

The API is under `/api/v1`. [docs/API.md](docs/API.md) walks through it from sign-in to the brief, with an example client, and FastAPI shows all routes at http://127.0.0.1:8504/docs. The main ones are `POST /scouts` (create a scout and start a run), `POST /runs/{id}/answers` (answer a pause), `GET /runs/{id}/events` (live progress), `GET /runs/{id}` (the brief with its claims), `GET /runs/{id}/steps` (the trace) and `GET /runs/{id}/postings` (every ad and what happened to it).

**Webhooks.** `POST /api/v1/webhooks` with `{"url": "...", "events": ["run.completed"]}` registers a URL for `run.needs_input`, `run.completed` or `run.failed`. The answer includes a `secret`, shown only once. Each delivery is a JSON body with headers `x-scour-event`, `x-scour-timestamp` and `x-scour-signature: sha256=<HMAC-SHA256 of "timestamp.body" with the secret>`. Reject bodies older than 5 minutes. A failed delivery is tried 3 times, and the last result shows in `GET /api/v1/webhooks`. URLs that point at private or local addresses are refused unless `SCOUR_WEBHOOK_ALLOW_PRIVATE=1`, and redirects are not followed. [examples/webhook_receiver.py](examples/webhook_receiver.py) is a small receiver that checks the signature:

```bash
SCOUR_WEBHOOK_SECRET=<secret> python examples/webhook_receiver.py 8600
```

## 7. Screenshots

<table>
  <tr>
    <td align="center"><img src="docs/images/answers.png" width="420" alt="Answers tab for Data analyst in Bengaluru, with the What changed strip and each answer linked to its ads"><br><sub>Answers, with what changed since the last run</sub></td>
    <td align="center"><img src="docs/images/claim-drawer.png" width="420" alt="Evidence lens for the pay band, listing the 6 ads counted and the 12 not counted"><br><sub>Every figure opens to the ads behind it</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/inbox-clarify.png" width="420" alt="Inbox with a paused run asking which kind of engineer and which city"><br><sub>A vague request pauses and asks</sub></td>
    <td align="center"><img src="docs/images/trace.png" width="420" alt="Decision log with model decisions on the left and rules, tools and the user on the right"><br><sub>The decision log: who decided what</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/compare.png" width="420" alt="Compare page with Data analyst in Pune against Bengaluru, and a note that the windows differ"><br><sub>Compare two runs</sub></td>
    <td align="center"><img src="docs/images/sources.png" width="420" alt="Sources page with web searches left, model tokens and 14 days of health per source"><br><sub>Sources, quota and health</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="docs/images/plan-approval.png" width="420" alt="A run waiting for plan approval, showing the planned titles, window and web search choice"><br><sub>The second pause: approve the plan</sub></td>
    <td align="center"><img src="docs/images/phone.png" width="190" alt="The roles overview on a phone"><br><sub>On a phone</sub></td>
  </tr>
</table>

All but the plan approval screenshot come from live runs on 13 and 14 December 2026. Plan approval comes from the offline fake mode, so its numbers are demo data. The Runs list is in [docs/images/runs.png](docs/images/runs.png).

This is the start of a real brief, for Data analyst in Bengaluru. Groq hit its rate limit on this run, so the template wrote the summary from the same computed figures:

> We found 17 matching Data analyst ads from 15 employers in Bengaluru, Karnataka, India over 60 days, 9 of them in the last week. None of the 17 ads disclosed pay. The most requested skills were Data analysis (9 of 17), Power BI (8 of 17), SQL (8 of 17).
>
> **Competitive** (Low confidence). 15 employers posted 17 matching ads in 60 days, so pay and ad quality will matter.

## 8. Samples and write-up

- [Two sample runs](samples/README.md), each with the brief as JSON and Markdown, the questions asked and the full decision trace
- [One-page write-up](WRITEUP.md): architecture, the pauses, failure modes and what's next

The bugs I hit while building it are tracked in keepsake, my error tracker, with the cause and the fix for each one.

---

<p align="center">Made by Nishant Bhardwaj</p>
