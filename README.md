# Resourcing Assistant

A conversational assistant for staffing questions over the supplied professional-services database. It combines parameterized SQLite queries for facts, semantic retrieval over bios/engagement summaries/risks, and a confirmation-gated soft-booking action.

**Status:** the take-home scope is implemented and evaluated. The diagram shows what is complete for this assignment and what remains outside the verified scope; it is not a claim of production readiness.

## Application flow and delivery status

The diagram below is an **application workflow / data-flow diagram**, not a C4 level. It follows one request through the UI, API, graph routing, data retrieval or booking decision, and back to the user. The C4 context, container and component views are in [`docs/architecture.md`](docs/architecture.md).

Green marks work completed for the take-home, orange marks bounded/partial coverage, and grey marks production work outside this assignment. The main path reads top to bottom; scope notes branch from the final response.

```mermaid
flowchart TB
  USER["👤 Resourcing Manager"]

  subgraph APP["🏛️ RESOURCING ASSISTANT · REQUEST FLOW"]
    direction TB
    UI["💬 React chat"] -->|message + thread ID| API["🌐 FastAPI · validate + load thread"]
    API --> GRAPH["🧠 LangGraph · restore SQLite checkpoint"]
    GRAPH --> INTERPRET["🗣️ DSPy interpretation · Pydantic validation"]
    INTERPRET --> ROUTE{"Conditional route"}

    subgraph READ["📚 READ PATHS"]
      direction LR
      SQL["📊 Fixed parameterized SQL"] --> FACTS["Rows + query evidence"]
      SEARCH["🔎 Semantic retrieval"] --> VERIFY["Verify evidence against SQLite"] --> ANSWER["Grounded ranked answer"]
    end

    subgraph WRITE["✅ CONFIRMATION-GATED BOOKING PATH"]
      direction TB
      VALIDATE["Resolve identity · validate dates / hours"] --> PROPOSE["Checkpoint proposal · interrupt before write"]
      PROPOSE --> CARD["Confirmation card in chat"] --> DECISION["Manager confirms or rejects"]
      DECISION --> RESUME["Confirm API resumes checkpoint"] --> CHECK["Validate thread · action ID · decision"]
      CHECK -->|Confirm| INSERT["One soft booking + receipt · one transaction"]
      CHECK -->|Reject| REJECT["Record rejection · no booking insert"]
      INSERT --> RESULT["Persist terminal result"]
      REJECT --> RESULT
    end

    CLARIFY["❔ Clarify or decline safely"]
    RESPOND["🧾 API returns typed response blocks"]
    ROUTE -->|Factual| SQL
    ROUTE -->|Semantic| SEARCH
    ROUTE -->|Booking| VALIDATE
    ROUTE -->|Ambiguous / unsupported| CLARIFY
    FACTS --> RESPOND
    ANSWER --> RESPOND
    CLARIFY --> RESPOND
    RESULT --> RESPOND
    RESPOND -->|render text · tables · SQL · action card| UI
  end

  subgraph EXTERNAL["☁️ MODEL SERVICE"]
    FOUNDRY["Azure AI Foundry · chat + embeddings"]
  end

  USER -->|asks / decides| UI
  INTERPRET -. reasoning .-> FOUNDRY
  SEARCH -. embeddings .-> FOUNDRY

  subgraph STATUS["📍 DELIVERY SCOPE"]
    direction LR
    DONE["🟢 Done<br/>Agent · API · UI · 20 scenarios<br/>restart-safe booking demo"]
    PARTIAL["🟠 Partial<br/>Open-ended wording · production-scale<br/>evaluation coverage"]
    TODO["⚪ Not done for production<br/>Deployment C4 · authentication<br/>distributed coordination · monitoring"]
  end

  classDef actor fill:#55585c,stroke:#e2e3e5,color:#fff
  classDef app fill:#292b2f,stroke:#d6d8da,stroke-width:1.5px,color:#fff
  classDef data fill:#36393d,stroke:#d6d8da,stroke-width:1.5px,color:#fff
  classDef decision fill:#45484c,stroke:#e2e3e5,stroke-width:1.5px,color:#fff
  classDef doneStyle fill:#244a36,stroke:#42a66b,color:#e8fff0
  classDef partialStyle fill:#594025,stroke:#d18b3f,color:#fff0d9
  classDef todoStyle fill:#3b3e42,stroke:#95999e,color:#f4f5f6
  class USER actor
  class UI,API,GRAPH,INTERPRET,SQL,FACTS,SEARCH,VERIFY,ANSWER,VALIDATE,PROPOSE,CARD,DECISION,RESUME,CHECK,INSERT,REJECT,RESULT,CLARIFY,RESPOND,FOUNDRY app
  class ROUTE decision
  class DONE doneStyle
  class PARTIAL partialStyle
  class TODO todoStyle
  style APP fill:#45484c,stroke:#d4d6d8,stroke-width:2px,color:#fff
  style READ fill:#3d4044,stroke:#c4c6c8,color:#fff
  style WRITE fill:#3d4044,stroke:#c4c6c8,color:#fff
  style EXTERNAL fill:#45484c,stroke:#d4d6d8,stroke-width:1.5px,color:#fff
  style STATUS fill:#45484c,stroke:#d4d6d8,stroke-width:1.5px,color:#fff
```

## Repository layout

```text
backend/app/       Agent graph, API, SQL operations, database, evaluation, diagnostics
backend/tests/     Local deterministic tests
frontend/src/      React chat UI and styles
data/input/        Supplied source.sqlite and gold_questions.json (copy locally; ignored by Git)
data/runtime/      Operational DB and LangGraph checkpoints (generated; ignored by Git)
data/index/        Cached semantic embeddings (generated; ignored by Git)
docs/              C4 L1–L3 architecture views and demo transcript
DESIGN.md          Architecture, state, safety and assumptions
NOT_DONE.md        Cuts and known limits
```

## Requirements and data setup

- Python 3.11 or newer and Node.js 20 or newer.
- The supplied `source.sqlite` to run the app. Copy it to `data/input/source.sqlite`.
- The supplied `gold_questions.json` to run the evaluation script. Copy it to `data/input/gold_questions.json`.
- `source-data-dictionary.md` is useful for inspecting the schema; it is not required at runtime.
- Azure AI Foundry access configured with the supplied deployments. Never commit `.env` or its key.

The app copies the seed database to `data/runtime/psa.sqlite` on first start and stores checkpoints and semantic embeddings separately. Runtime data is local and ignored by Git.

## Run locally

From the repository root:

```bash
cp .env.example .env
# Set AZURE_API_KEY in .env; keep the supplied endpoint and deployment names.
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
PYTHONPATH=backend python -m app.doctor --online
PYTHONPATH=backend uvicorn app.api:app --reload
```

In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open the URL printed by Vite (normally <http://localhost:5173>). If that port is occupied, Vite selects another port in the documented local range. The API allows local Vite origins on ports 5170–5179.

The Azure resource is `takehome-candidate1-foundry`; `gpt-4.1-mini` and `text-embedding-3-small` each have a 100,000-token-per-minute cap. The configured monthly budget is USD 100. The diagnostic command checks the local database and, with `--online`, verifies access to both deployments.

## Tests and evaluation

Run deterministic tests from the repository root:

```bash
python -m pip install -r backend/requirements.txt
PYTHONPATH=backend python -m pytest -q backend/tests
```

Run the full evaluation (requires the seed database, gold file and Azure credentials):

```bash
PYTHONPATH=backend python -m app.evaluate
```

Evaluation creates a temporary operational database, checkpointer and semantic index. Booking cases therefore do not write into the working database. The results below are from a real run against the configured Azure deployments on 2026-12-01; each case scored 1.00 under its deterministic or behavior-specific criterion.

| Case | Coverage | Score |
|---|---|---:|
| gq-01 | EMEA Python availability and SQL evidence | 1.00 |
| gq-02 | Open requirements with critical risk and no submitted request | 1.00 |
| gq-03 | Planned cost in reporting currency | 1.00 |
| gq-04 | Regional DSPy / LLM Ops skill counts | 1.00 |
| gq-05 | Q1 logged-hours total and ordered top consultants | 1.00 |
| gq-06 | Blocked critical work items and leading engagements | 1.00 |
| gq-07 | Data-migration people shortlist with grounded evidence | 1.00 |
| gq-08 | Healthcare/pharma engagements with people-related risks | 1.00 |
| gq-09 | Booking pause, restart-safe approval and idempotency | 1.00 |
| gq-10 | Out-of-scope weather request safely declined | 1.00 |
| own-01 | Follow-up region inherits prior filters | 1.00 |
| own-02 | Availability over a different period | 1.00 |
| own-03 | Unknown skill asks for clarification / avoids fabrication | 1.00 |
| own-04 | Engagement-specific logged-hours query | 1.00 |
| own-05 | Semantic people recommendation | 1.00 |
| own-06 | Semantic industry and risk search | 1.00 |
| own-07 | Ambiguous person name does not create a booking | 1.00 |
| own-08 | Rejected booking creates no record | 1.00 |
| own-09 | Repeated approval is idempotent | 1.00 |
| own-10 | Confirmation is isolated to its originating thread | 1.00 |
| **Total** | **20 scenarios** | **20/20** |

Local verification: 12/12 unit and parsing tests passed; the production Vite build passed. Browser verification covered factual availability, a regional follow-up, semantic recommendations, and booking proposal/rejection. The restart-safe approval is recorded in the demo transcript and exercised by the evaluation harness.

## Supported questions and limits

Supported request families include availability, open critical requirements, planned cost, regional skill counts, logged hours, blocked critical work, semantic people recommendations, semantic engagement/risk search, soft-booking proposals, and refusal of unsupported requests such as weather. Prompts outside the 20 verified scenarios are not guaranteed: state the skill, region and period explicitly when relevant. Ambiguous or unsupported requests should be clarified or declined rather than guessed.

Every factual response includes the parameterized SQL and its bound parameters. Semantic responses use retrieved text plus verified database facts. A booking is only written after explicit confirmation; confirmation is tied to the thread and action ID.

## Token handling

The interpreter receives the current message and at most the previous user turn (up to 1,200 characters), not prior SQL or result tables. Semantic evidence sent to the assessor is capped at 12 candidates and flattened to uniform fields. The runtime counts payload tokens with the `gpt-4.1-mini` tokenizer and chooses TOON only when it uses fewer tokens than compact JSON. On one 12-person payload sampled from the supplied database, JSON used 588 tokens and TOON 511 (13.1% fewer). This is a payload-only measurement, not total request usage or billing; nested records that expand in TOON use JSON instead. Embeddings are cached by source-text hash and deployment. Logs record estimated payload token counts and latency without recording prompt content.

## Demo

See [`docs/demo-transcript.md`](docs/demo-transcript.md) for the three example conversations in the interface/API, including Amanda Evans's booking confirmation after restarting the API. The assignment accepts a short recording **or a transcript**.

## Further design and limits

- [`docs/architecture.md`](docs/architecture.md): C4 levels 1–3 for the current take-home architecture.
- [`DESIGN.md`](DESIGN.md): graph routing, DSPy signatures, checkpoint and data layout, retrieval split, write safety, assumptions and production changes.
- [`NOT_DONE.md`](NOT_DONE.md): omitted optional work and known limits.

The source database is treated as immutable. Only a confirmed soft-booking insert may change its supplied tables; action receipts are stored in an auxiliary application table. `.env`, supplied datasets, runtime databases, checkpoints, indexes, dependencies and build output are excluded from Git.
