# C4 architecture views

These C4 level 1–3 views describe the **current take-home implementation**. They are not a production target architecture. The workflow diagram in the [README](../README.md#application-flow-and-delivery-status) describes request and control flow; it is not a C4 view.

## Level 1 · System context

The resourcing manager uses the assistant to ask staffing questions and request soft bookings. Azure AI Foundry is the only external runtime service. The supplied PSA database is copied into the local application database during setup, so it is shown inside the system at container level rather than as a live external dependency.

```mermaid
C4Context
  title C4 L1 · Resourcing Assistant system context

  Person(manager, "Resourcing Manager", "Asks staffing questions and confirms or rejects proposed soft bookings.")
  System(assistant, "Resourcing Assistant", "Answers grounded staffing questions and creates a soft booking only after confirmation.")
  System_Ext(foundry, "Azure AI Foundry", "Provides gpt-4.1-mini for reasoning and text-embedding-3-small for semantic retrieval.")

  Rel(manager, assistant, "Asks questions; reviews and confirms booking proposals", "Web chat")
  Rel(assistant, foundry, "Uses chat and embedding models", "HTTPS / Azure OpenAI API")
```

## Level 2 · Containers

The app runs locally as a React/Vite frontend and one Python process containing FastAPI and LangGraph. Three local SQLite files have separate roles: source/operational PSA data and booking receipts, graph checkpoints, and cached semantic embeddings.

```mermaid
C4Container
  title C4 L2 · Resourcing Assistant containers

  Person(manager, "Resourcing Manager", "Uses the chat UI.")
  System_Ext(foundry, "Azure AI Foundry", "gpt-4.1-mini and text-embedding-3-small")

  System_Boundary(system, "Resourcing Assistant · local take-home") {
    Container(web, "Chat UI", "React, Vite", "Sends messages, restores thread history and renders text, tables, SQL and booking confirmations.")
    Container(api, "API and agent", "Python 3.11, FastAPI, LangGraph, DSPy", "Validates requests, routes agent work, manages conversation state and gates booking writes.")
    ContainerDb(psa, "Operational PSA database", "SQLite", "Copy of source.sqlite; source rows plus auxiliary action receipts. Only confirmed soft bookings are inserted into supplied tables.")
    ContainerDb(checkpoints, "Graph checkpoints", "SQLite", "Persists LangGraph state by thread so pending actions survive API restarts.")
    ContainerDb(semanticIndex, "Semantic index", "SQLite", "Caches embeddings for bios, engagement summaries and risk descriptions.")
  }

  Rel(manager, web, "Uses", "Browser")
  Rel(web, api, "Creates threads, sends messages and decisions", "HTTP / JSON")
  Rel(api, psa, "Reads facts; writes confirmed soft bookings", "SQLite")
  Rel(api, checkpoints, "Reads and writes graph state", "LangGraph SQLite checkpointer")
  Rel(api, semanticIndex, "Reads and refreshes cached embeddings", "SQLite")
  Rel(api, foundry, "Calls reasoning and embedding deployments", "HTTPS / Azure OpenAI API")
```

## Level 3 · Backend components

The component view expands the Python API-and-agent container. The model interprets and assesses evidence, while query construction, entity validation, persistence and the booking transaction remain in application code.

```mermaid
C4Component
  title C4 L3 · API and agent components

  Container(web, "Chat UI", "React, Vite", "Conversation interface and typed response rendering.")
  ContainerDb(psa, "Operational PSA database", "SQLite", "Copied PSA source data and action receipts.")
  ContainerDb(checkpoints, "Graph checkpoints", "SQLite", "Persistent LangGraph thread state.")
  ContainerDb(semanticIndex, "Semantic index", "SQLite", "Cached source-text embeddings.")
  System_Ext(foundry, "Azure AI Foundry", "Chat and embedding model deployments.")

  Container_Boundary(backend, "Python API and agent process") {
    Component(routes, "Thread API", "FastAPI + Pydantic", "Creates threads, handles messages, returns history and accepts booking decisions.")
    Component(graph, "Conversation graph", "LangGraph", "Owns conditional routing, state transitions, interrupt and resume behavior.")
    Component(modelSteps, "Reasoning modules", "DSPy + Pydantic", "Interprets requests, plans semantic searches and assesses supplied evidence.")
    Component(sqlOps, "Structured query operations", "Parameterized SQLite", "Runs the fixed factual query families and returns result rows with SQL and parameters.")
    Component(semantic, "Semantic retrieval", "Azure embeddings + local similarity", "Retrieves free-text evidence, then verifies candidate facts against the PSA database.")
    Component(booking, "Booking action", "Python + SQLite transaction", "Validates the pending action; inserts one confirmed soft booking and receipt atomically, or records rejection.")
    Component(checkpoint, "Checkpoint adapter", "LangGraph SQLiteSaver", "Persists and restores graph state for each thread.")
  }

  Rel(web, routes, "Sends messages and confirmation decisions", "HTTP / JSON")
  Rel(routes, graph, "Invokes graph and resumes pending actions", "In-process")
  Rel(graph, modelSteps, "Requests interpretation, planning and evidence assessment", "DSPy modules")
  Rel(graph, sqlOps, "Dispatches validated factual operations", "In-process")
  Rel(graph, semantic, "Dispatches semantic requests", "In-process")
  Rel(graph, booking, "Pauses for confirmation, then resumes the action", "In-process")
  Rel(graph, checkpoint, "Saves and restores thread state", "SQLite checkpointer")
  Rel(sqlOps, psa, "Reads structured facts", "Parameterized SQL")
  Rel(semantic, semanticIndex, "Reads and updates cached vectors", "SQLite")
  Rel(semantic, psa, "Verifies facts and joins candidate entities", "SQLite")
  Rel(booking, psa, "Writes confirmed booking and receipt", "BEGIN IMMEDIATE transaction")
  Rel(modelSteps, foundry, "Calls chat model", "HTTPS")
  Rel(semantic, foundry, "Requests embeddings", "HTTPS")
```

## Production boundary

These views capture local software and data boundaries only. A production C4 deployment view, hosting topology, identity boundary, network rules, secrets management, backup/recovery, distributed concurrency and operational ownership remain undecided. Those decisions should be made before treating these diagrams as a production architecture.
