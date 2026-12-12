# scour.

Local hiring research workspace. Create an account to save searches, resume clarification, edit the scope and archive or restore older requests. Run a reviewed scope to save matching evidence from Ashby and Greenhouse. The search starts at 30 days and can widen to 60 days for sparse results. The dashboard shows a market brief with demand, pay coverage, verified skills, an outlook and numbered posting evidence. Download the saved brief as JSON or Markdown. For saved evidence from an older build, run the search again to generate a brief.

## Run locally

Use Python 3.12. From the checkout in PowerShell, run

~~~powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
if (!(Test-Path .env)) { Copy-Item .env.example .env }
.venv\Scripts\python.exe -m uvicorn app:app --host 127.0.0.1 --port 8502
~~~

Open http://127.0.0.1:8502 and create an account with a password of at least 12 characters. Choose a city or region from the suggestions to save its country and region with the request. The bundled GeoNames data covers India and the United States and requires no API key. See data/README.md for attribution. Start a search with Data analyst in Bengaluru for direct review or Engineer in Texas for clarification. Submitted requests persist and appear in Saved searches. Use the status filter to locate archived searches and restore them. A page reload clears unsubmitted inputs.

Accounts, sessions and LangGraph checkpoints use SQLite files under the ignored .local directory. Set SCOUR_DATA_DIR to use a different private directory. Use a single Uvicorn worker for this local implementation. Before any shared deployment, configure HTTPS and secure cookies with SCOUR_SECURE_COOKIE=1, persistent storage and login protection. Accounts currently have individual workspaces without invitations or role permissions.

The offline flow works without credentials. To run research, configure GROQ_API_KEY. Keep values in the local .env file. Never put real values in .env.example.

## Test

~~~powershell
.venv\Scripts\python.exe -m pytest -q
~~~

## Check provider access

Run the probe for ashby, groq or all. Ashby requires no credentials.

~~~powershell
.venv\Scripts\python.exe provider_probe.py all
~~~

The Ashby check reports coverage and field counts for Bengaluru and Austin from seven configured public employer boards. These counts describe the checked sample. The adapter does not estimate regional market totals. The Groq check uses an empty synthetic result to verify tool calling and strict schema output in separate calls. The probe prints no credentials, raw listings or provider error bodies.
