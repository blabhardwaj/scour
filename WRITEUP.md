# scour. technical write-up

scour. turns a hiring request, a role and a place in India or the United States, into a market brief: how many ads there are, what they pay, which skills employers ask for, and how hard the role is to fill. Every figure links to the ads it came from. It runs as a FastAPI service with a React dashboard, and other dashboards can use the same `/api/v1` API and webhooks.

## Architecture

One LangGraph graph runs each request: assess, clarify (pause), plan, review (optional pause), agent, tools, enough?, broaden (at most twice), select, skills (batches in parallel) and write the brief. Groq `gpt-oss-120b` makes the real choices. It drafts the search titles and window, picks each tool call (employer boards or Google Jobs, which title, which page) and chooses how to broaden when there are too few ads. Code checks every choice: only approved titles, window limits, a call budget and at most 6 web searches a run. Rejected calls are logged, not silently fixed. Ads come from 59 Ashby, Greenhouse and Lever boards with no key, and from Google Jobs through SerpApi's free plan, which is the only route to LinkedIn, Indeed and Naukri listings.

## Human in the loop

A vague request ("Engineer in Texas") pauses with up to three questions and shows up in the Inbox. The answers resume the same LangGraph thread from its SQLite checkpoint. If plan review is on, a second pause shows the model's plan for approval or editing. Location and role never change on their own. When the model widens the window or turns on web search, that step is written into the brief's notes and the trace.

## Keeping numbers honest

Python computes every figure as a claim with a formula, a confidence level and the ads it counts. The hiring outlook is always Favourable, Competitive or Hard to fill, set by a rule. The model writes the summary, but the text is kept only if every number in it appears in the claims it cites. Otherwise a template writes it from the same claims. The dashboard shows who decided each step (model, rule, tool or you), and any figure opens to the ads counted and not counted.

## Failure modes I have seen

- Groq rate limits. The Bengaluru sample fell back to the template summary and says so.
- A Google Jobs search timing out. The step is marked failed, the run carries on with the other calls, and the Sources page shows that day as partly failed.
- Too few ads. The model broadens at most twice, then the brief reports what it found with Low confidence instead of guessing.
- Quota. SerpApi gives 250 searches a month. scour. stops at 240. Weekly scheduled runs skip web search when fewer than 46 are left, so 40 stay for runs people start, and the brief notes why.

## Limits and what's next

Counts are ads found in the searched sources, not every vacancy, and say nothing about candidate supply. Pay bands need 5 ads with pay in one currency and period. Indian ads rarely publish pay, so Bengaluru often has no band. The model reads at most 48 ads a run for skills. Next I would add more sources whose terms allow this use, API tokens for integrations instead of the session cookie, private hosting, and a test set for matching title variants and pay periods.
