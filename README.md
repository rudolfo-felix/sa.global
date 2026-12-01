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

Open http://localhost:5173. Foundry resource: `takehome-candidate1-foundry`. Deployments `gpt-4.1-mini` and `text-embedding-3-small` each have a 100,000 TPM cap. The monthly budget is `takehome-candidate1-budget` (USD 100). Use batching and reuse the semantic index when building out a larger corpus.

## Evaluation and tests

Run local deterministic data checks with `pytest backend/tests`. Run the gold runner with `PYTHONPATH=backend python -m app.evaluate` from the repository root. The harness applies the supplied scoring rules. Write scenarios require clean database copies. Include the measured 10 gold and 10 custom scenario results here before submission.

| Suite | Status | Notes |
|---|---|---|
| Unit and SQL checks | Pending run | Local SQLite, no Azure calls |
| 10 official gold questions | Pending agent run | Must report real scores |
| 10 additional scenarios | Pending agent run | Include follow-ups, rejection, retries and thread isolation |
| Browser end-to-end | Pending run | Include API restart before booking confirmation |

## Demo transcript

Add a transcript captured from the running web interface showing a factual availability answer with SQL, a semantic data-migration recommendation with evidence, and Amanda Evans's soft booking confirmed after restarting the API.

## Data and security

Never commit `.env`, runtime databases, checkpoints, embeddings or credentials. The only write against source tables is an approved insert into `bookings`. The assistant-action receipt table is auxiliary application state. The original supplied rows are preserved.
