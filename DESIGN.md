# Design

## Graph and model signatures

The LangGraph routes an interpreted request to a factual query, semantic retrieval, booking proposal, clarification or out-of-scope response. Conditional edges validate required slots before running a factual query or booking proposal. A successful proposal reaches a LangGraph `interrupt`; the confirmation endpoint resumes that checkpoint with the action ID and decision. A second conditional edge routes only a matching approve/reject decision to the write node. `InterpretRequest` classifies intent and extracts parameters. `PlanSemanticSearch` decomposes semantic concepts. `EmbedTexts` calls the configured embedding deployment. `AssessEvidence` selects candidates from supplied excerpts and verified facts. Every model call is encapsulated in a DSPy signature/module and all outputs are validated before use.

## State and retrieval

LangGraph checkpoints live in `data/runtime/checkpoints.sqlite`, keyed by thread ID. The operational PSA copy and idempotency receipts live in `data/runtime/psa.sqlite`. Structured questions use fixed parameterized SQL operations. Bios, engagement summaries and risk descriptions are indexed separately by source ID and embedding version, then joined back to verified SQLite facts. Avatar blobs are ignored.

## Safe write

The graph stores a booking proposal and waits before any write. Confirmation is associated with its thread and action ID. A transaction inserts the soft booking and a unique application receipt together. A retry returns the prior booking ID. Rejection creates no booking. The original database is retained as the seed for the operational copy.

## Assumptions and limitations

`REFERENCE_DATE` defaults to 2026-04-01 UTC. The official availability question uses the supplied 520-hour capacity. Other periods assume eight hours per weekday without holidays. Booking overlap follows the supplied reference SQL. Dates use UTC and query windows are start-inclusive/end-exclusive. The semantic implementation depends on valid Azure credentials and deployments. Local deterministic SQL checks can run without Azure.

Known production changes include distributed concurrency control, authentication and authorization, migration management, observability, rate limiting, a managed database, and a broader evaluation set. AI coding assistants were used to implement and review this take-home.
