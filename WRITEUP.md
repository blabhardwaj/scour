# scour. technical write-up

scour. is a local hiring-market research workspace for India and the United States. A hiring manager enters a role and selects a city or region. The app checks configured employer boards and saves a brief with demand, pay coverage, skills, an evidence-qualified hiring outlook, and posting links. I chose a small, inspectable source set so every figure can be reproduced from visible evidence.

## Architecture

FastAPI serves the browser interface and owns authentication and search ownership. The intake StateGraph assesses the role and location. A clear request can proceed to scope review. A vague request routes to clarification. An explicit Run search starts a research graph that asks Groq for a typed tool call, validates its scope, fetches Ashby and Greenhouse results, and builds a brief. The tool matches title and location, deduplicates stable IDs and links, and may extend the window from 30 to 60 days. I kept the location and widening rules in Python so the model cannot silently move the search.

## Human in the loop

LangGraph interrupts before research when it needs more information. SQLite persists the thread, and the application verifies search ownership and the current interruption ID before accepting answers. Engineer in Texas paused for role specialisation and location. After I chose software engineer in Austin, the same search resumed and retained both questions and answers. A second vague answer sends the user back to the editor.

## Evidence and failure modes

Python computes demand and pay summaries. Groq reads redacted excerpts in batches to propose skills, and the code checks each skill against its cited excerpt. A model error can fall back to local skill matching. Rate limits and timeouts leave the previous brief available. The live Bengaluru run reviewed 21 postings and Austin reviewed four. Neither had enough comparable structured pay for a salary band. Coverage depends on the configured employer boards. The brief cannot establish total market vacancies or candidate supply.

## What I would improve

I would first broaden employer coverage and build a benchmark for matching title variants, location aliases and compensation periods. I would add durable hosting with monitored quotas and longer-running jobs if usage grew. The current SQLite deployment targets a single local process, and its scoped data and evidence links make the assumptions easy to inspect in a review.
