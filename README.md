# scour.

Local hiring research workspace. Create an account to save searches, resume clarification, edit the scope and archive or restore older requests. Run a reviewed scope to save matching evidence from Ashby and Greenhouse. The search starts at 30 days and can widen to 60 days for sparse results. The dashboard shows a market brief with demand, pay coverage, verified skills, an outlook and numbered posting evidence. Download the saved brief as JSON or Markdown. For saved evidence from an older build, run the search again to generate a brief.

## Run locally

Use Python 3.12. From the checkout in PowerShell, run

~~~powershell
py -3.12 -m venv .venv
uv pip install --python .venv\Scripts\python.exe -e "backend[dev]"
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.venv\Scripts\python.exe -m uvicorn scour.api.main:app --host 127.0.0.1 --port 8502
~~~

Open http://127.0.0.1:8502 and create an account with a password of at least 12 characters. Choose a city or region from the suggestions to save its country and region with the request. The bundled GeoNames data covers India and the United States and requires no API key. See [location data attribution](backend/scour/data/README.md). Submitted requests persist in Saved searches. The status filter lets you find and restore archived searches. A page reload clears unsubmitted inputs.

Accounts, sessions and LangGraph checkpoints use SQLite files under the ignored .local directory. Set SCOUR_DATA_DIR to use a different private directory. Use a single Uvicorn worker for this local implementation. Before any shared deployment, configure HTTPS and secure cookies with SCOUR_SECURE_COOKIE=1, persistent storage and login protection. Accounts currently have individual workspaces without invitations or role permissions.

Sign-in, location selection and clarification work offline. To run research, set `GROQ_API_KEY` in your local `.env` before starting Uvicorn. Keep `.env.example` free of credentials.

To run the whole app with no keys and no network calls, set `SCOUR_FAKE_SOURCES=1`. Job sources and the model are then replaced by offline fakes that make up ads for any title and place. Every brief made this way is demo data.

## Review the two paths

1. Enter **Software engineer**, select **Bengaluru, Karnataka, India**, and review the scope. The request goes straight to **Run search**.
2. Enter **Engineer**, select **Texas, United States**, and review the scope. Answer the role and location questions with **Software engineer** and **Austin, Texas, United States**. Then run the search.

Open the saved brief from the dashboard. Numbered references jump to the underlying postings. Download either format from the brief. Board coverage and pay availability vary between runs. A failed rerun leaves the last saved brief available.

## Layout

The Python package is in `backend/scour` (`agent`, `sources`, `analysis`, `api`, `data`), with tests in `backend/tests` and settings in `backend/pyproject.toml`. The current browser UI is in `web/`.

## Assessment materials

- [Two live sample briefs](samples/README.md)
- [One-page technical write-up](WRITEUP.md)

## Test

~~~powershell
cd backend
..\.venv\Scripts\python.exe -m pytest -q
~~~

## Check provider access

Run the probe for boards, web, groq or all. Boards require no credentials; web needs `SERPAPI_API_KEY` and groq needs `GROQ_API_KEY`.

~~~powershell
.venv\Scripts\python.exe -m scour.probe all
~~~

The Ashby check reports coverage and field counts for Bengaluru and Austin from seven configured public employer boards. These counts describe the checked sample. The adapter does not estimate regional market totals. The Groq check uses an empty synthetic result to verify tool calling and strict schema output in separate calls. The probe prints no credentials, raw listings or provider error bodies.
