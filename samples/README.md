# scour. samples

Two live runs from 13 December 2026, exported from the local app with the API. Ads came from 59 employer boards (Ashby, Greenhouse, Lever) and Google Jobs through SerpApi.

| Run | Input | What happened | Files |
|---|---|---|---|
| Clear request | Data analyst in Bengaluru, Karnataka, India (run 2) | Went straight to the plan. The model chose a 60-day window. 17 ads kept from 15 employers. None published pay, so there is no band. Groq hit its rate limit while writing the summary, so the template wrote it, and the brief says so | [JSON](clear-bengaluru/brief.json) · [Markdown](clear-bengaluru/brief.md) · [trace](clear-bengaluru/trace.json) |
| Clarified request | Engineer in Texas, United States | Paused with two questions: which kind of engineer, and the whole state or one city. Answered "Software engineer" and "Austin". Board search found 1 ad, so the model turned on web search to broaden. 18 ads kept, pay band from 6 of them. The summary prints the median as $172,337.5; later runs give the model whole numbers | [JSON](clarified-austin/brief.json) · [Markdown](clarified-austin/brief.md) · [trace](clarified-austin/trace.json) |

- `brief.json` is `GET /api/v1/runs/{id}`: the plan, the brief, every claim with its formula, confidence and ads, and what changed since the last run.
- `brief.md` is the Markdown download.
- `trace.json` is `GET /api/v1/runs/{id}/steps`: every decision in order, with who made it (model, rule, tool or you), tokens and web searches.

Counts are ads found in the searched sources, not every vacancy. Rerunning gives different results as ads change. The exports hold derived figures, ad titles, employers and links. They hold no job description text and no account data.
