# Resourcing Assistant

A local conversational staffing assistant built with LangGraph, DSPy, FastAPI, SQLite and React. Structured answers expose their SQL and bound parameters. Semantic answers use Azure embeddings with source-backed facts. Soft bookings require an explicit confirmation.

## Quick start

Requirements: Python 3.11+, Node.js 20+, and the three supplied data files. Place `source.sqlite`, `source-data-dictionary.md` and `gold_questions.json` in `data/input/`. The supplied SQLite database is copied into `data/runtime/psa.sqlite` on first start. The other two files remain evaluation/documentation inputs.

```bash
cp .env.example .env
# Add the Azure key to AZURE_API_KEY in .env
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
python -m app.doctor --online
uvicorn app.api:app --app-dir backend --reload
```

In another terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open the URL printed by Vite (normally http://localhost:5173). If that port is occupied, Vite automatically selects the next free port. The API permits only local Vite origins on ports 5170–5179. Foundry resource: `takehome-candidate1-foundry`. Deployments `gpt-4.1-mini` and `text-embedding-3-small` each have a 100,000 TPM cap. The monthly budget is `takehome-candidate1-budget` (USD 100). Use batching and reuse the semantic index when building out a larger corpus.

## Evaluation and tests

Run local deterministic data checks with `pytest backend/tests`. Run the gold runner with `PYTHONPATH=backend python -m app.evaluate` from the repository root. The harness applies the supplied scoring rules. Write scenarios require clean database copies. Include the measured 10 gold and 10 custom scenario results here before submission.

| Suite | Status | Notes |
|---|---|---|
| Unit, parsing and serialization checks | **12/12 passed** | Local SQLite, no Azure calls |
| 10 official gold questions | **10/10 passed** | Actual agent run with configured Azure deployments, reference date 2026-04-01 |
| 10 additional scenarios | **10/10 passed** | Actual graph run for follow-ups, semantic requests, ambiguity, rejection, retries and thread isolation |
| Browser end-to-end | Passed | Live UI checked availability, regional follow-up, semantic recommendation, April 1–30 booking proposal and rejection; API restart/confirmation is captured in `docs/demo-transcript.md`. |

The evaluator runs against a fresh temporary copy of the supplied SQLite file and a temporary checkpoint/index directory. It never writes evaluation bookings into the working database. Run with `PYTHONPATH=backend python -m app.evaluate`. The gold scoring uses the provided rules, including exact IDs, numeric tolerances, semantic evidence and booking behavior.

## Prompt coverage and token handling

The UI is a conversational input for these supported request families: availability by skill/region/period, open critical requirements, planned cost, skill counts by region, logged hours by engagement/period, blocked critical work, semantic people recommendations, semantic engagement/risk search, soft-booking proposals, and out-of-scope weather refusal. The full ten official questions and ten named custom scenarios are verified against the actual agent and Azure deployments. This does not guarantee correct handling of every arbitrary wording or unrelated request; unclear, unsupported or invalid requests should be clarified or refused. Dates and supported skills should be stated explicitly where possible.

The interpreter receives the current message and only the previous user turn (up to 1,200 characters), not the prior SQL/table response. Semantic candidate evidence is capped at 12 items and flattened to uniform fields. The runtime counts the candidate payload with the `gpt-4.1-mini` tokenizer and chooses TOON only when it is smaller than compact JSON. On a 12-person payload sampled from the supplied database, the measured payload was 588 tokens as compact JSON and 511 as TOON (13.1% fewer); this is a payload-only measurement, not a total request or cost claim. Nested evidence that TOON expands falls back to JSON. Embeddings are cached by source text hash and deployment. Logs record estimated input/output payload tokens, latency and chosen evidence format without recording prompt contents. DSPy output is parsed as JSON and validated with Pydantic before routing; candidate IDs from evidence assessments must match the supplied shortlist.

## Demo transcript

See [`docs/demo-transcript.md`](docs/demo-transcript.md) for the captured API conversation transcript showing a factual availability answer with SQL, a semantic data-migration recommendation with evidence, and Amanda Evans's soft booking confirmed after restarting the API. The interface renders these same response blocks.

## Data and security

Never commit `.env`, runtime databases, checkpoints, embeddings or credentials. The only write against source tables is an approved insert into `bookings`. The assistant-action receipt table is auxiliary application state. The original supplied rows are preserved.
