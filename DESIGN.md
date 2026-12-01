# Design

## Graph and model steps

The LangGraph starts by interpreting the latest message and compact prior user context. Conditional edges route it to one of six fixed factual SQL operations, semantic retrieval, a booking proposal, clarification, or an out-of-scope response. Before factual queries and booking proposals, conditional edges check that required slots are present. SQL statements, table names and joins are defined in code; user/model values are passed as parameters.

Every model call is a DSPy module with an explicit signature: `InterpretRequest` classifies intent and extracts slots; `PlanSemanticSearch` derives concepts and structured filters; `EmbedTexts` calls the configured embedding deployment; and `AssessEvidence` ranks candidates using supplied excerpts and verified facts. Pydantic validates model output before routing or rendering. The model cannot introduce arbitrary SQL or unsupported operations.

## State and data

LangGraph checkpoints are stored in `data/runtime/checkpoints.sqlite`, keyed by thread ID. This lets the API resume an interrupted booking confirmation after a process restart. The working PSA database is `data/runtime/psa.sqlite`, copied from the supplied `data/input/source.sqlite` on first start. A unique auxiliary receipt table makes booking decisions idempotent. The supplied rows are otherwise treated as immutable.

Structured questions run parameterized SQLite queries and return their SQL and bound parameters with the results. Semantic retrieval indexes only `people.bio`, `engagements.summary` and `risks.description`; cached embeddings live in `data/index/semantic.sqlite` and are keyed by text hash and deployment. The resulting candidates are joined to SQLite facts before the answer is composed. Avatar blobs are ignored.

## Booking safety

A booking proposal is checkpointed before the graph interrupts. The API resumes it only with an explicit approve/reject decision matching the original thread and action ID. Approval writes one soft booking and its unique receipt in the same transaction; retry returns the existing booking ID. Rejection writes no booking. The React client renders the pending action from API state, not browser-only state.

## Assumptions and failure modes

The reference date defaults to `2026-04-01T00:00:00Z`. Availability follows the supplied gold query's booking-overlap rule and 520-hour capacity for March–May 2026; other periods assume eight hours per weekday and no holidays. Dates are UTC and query windows are start-inclusive/end-exclusive. Missing or ambiguous slots should produce clarification, and unsupported requests should be declined. The 20 evaluation scenarios are focused on the assignment, so they do not prove correctness for arbitrary phrasing.

## Production changes

For production, add authentication/authorization, distributed concurrency control, managed database and migration strategy, operational monitoring, rate limits and a broader evaluation corpus. MLflow, a DSPy optimizer, streaming and Docker were not needed for the take-home. AI coding assistants were used to implement and review the solution.
