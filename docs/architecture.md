# C4 architecture views

These C4 level 1–3 views describe the **current take-home implementation**. They are not a production target architecture. The workflow diagram in the [README](../README.md#application-flow-and-delivery-status) describes request and control flow; it is not a C4 view.

## Level 1 · System context

The resourcing manager uses the assistant to ask staffing questions and request soft bookings. Azure AI Foundry is the only external runtime service. The supplied PSA database is copied into the local application database during setup, so it is shown inside the system at container level rather than as a live external dependency.

```mermaid
C4Context
  title C4 L1 · Resourcing Assistant system context

  Person(manager, "Resourcing Manager", "Asks staffing questions; reviews booking proposals.")
  System(assistant, "Resourcing Assistant", "Answers grounded questions and creates bookings after confirmation.")
  System_Ext(foundry, "Azure AI Foundry", "Chat reasoning and text embeddings.")

  Rel(manager, assistant, "Uses chat")
  Rel(assistant, foundry, "Calls models")
  UpdateLayoutConfig($c4ShapeInRow="3", $c4BoundaryInRow="1")
```

## Level 2 · Containers

The app runs locally as a React/Vite frontend and one Python process containing FastAPI and LangGraph. Three local SQLite files have separate roles: source/operational PSA data and booking receipts, graph checkpoints, and cached semantic embeddings.

```mermaid
C4Container
  title C4 L2 · Resourcing Assistant containers

  Person(manager, "Resourcing Manager", "Uses the chat UI.")
  System_Ext(foundry, "Azure AI Foundry", "gpt-4.1-mini and text-embedding-3-small")

  System_Boundary(system, "Resourcing Assistant · local take-home") {
    Container(web, "Chat UI", "React, Vite", "Sends messages and renders typed response blocks.")
    Container(api, "API and agent", "Python, FastAPI, LangGraph, DSPy", "Routes requests, persists threads and controls booking writes.")
    ContainerDb(psa, "Operational PSA database", "SQLite", "Seed data and receipts; only confirmed soft bookings are inserted into supplied tables.")
    ContainerDb(checkpoints, "Graph checkpoints", "SQLite", "Thread state and pending actions survive API restarts.")
    ContainerDb(semanticIndex, "Semantic index", "SQLite", "Cached vectors for bios, summaries and risks.")
  }

  Rel(manager, web, "Uses")
  Rel(web, api, "Messages / decisions", "HTTP JSON")
  Rel(api, psa, "Read facts / write booking")
  Rel(api, checkpoints, "Thread state")
  Rel(api, semanticIndex, "Cached vectors")
  Rel(api, foundry, "Chat / embeddings", "HTTPS")
  UpdateLayoutConfig($c4ShapeInRow="2", $c4BoundaryInRow="1")
```

## Level 3 · Backend components

The component view expands the Python API-and-agent container. The model interprets and assesses evidence, while query construction, entity validation, persistence and the booking transaction remain in application code.

```mermaid
C4Component
  title C4 L3 · API and agent components

  Container(web, "Chat UI", "React/Vite", "Conversation interface.")
  ContainerDb(data, "Local SQLite stores", "SQLite files", "Operational PSA copy, graph checkpoints and semantic index; stored in separate files.")
  System_Ext(foundry, "Azure AI Foundry", "Chat and embedding deployments.")

  Container_Boundary(backend, "Python API and agent process") {
    Component(routes, "Thread API", "FastAPI/Pydantic", "Thread, message and confirmation endpoints.")
    Component(graph, "Agent graph", "LangGraph + DSPy", "Routes requests; interprets and assesses evidence; pauses for booking decisions.")
    Component(retrieval, "Data retrieval", "Parameterized SQL + semantic search", "Runs factual queries and retrieves verified text evidence.")
    Component(booking, "Booking action", "Python/SQLite transaction", "Writes one confirmed booking and receipt, or records rejection.")
  }

  Rel(web, routes, "HTTP JSON")
  Rel(routes, graph, "Invoke / resume")
  Rel(graph, retrieval, "Queries")
  Rel(graph, booking, "Confirm action")
  Rel(graph, data, "Checkpoint")
  Rel(retrieval, data, "Read facts / vectors")
  Rel(booking, data, "Confirmed write")
  Rel(graph, foundry, "Reasoning", "HTTPS")
  Rel(retrieval, foundry, "Embeddings", "HTTPS")
  UpdateLayoutConfig($c4ShapeInRow="2", $c4BoundaryInRow="1")
```

## Production boundary

These views capture local software and data boundaries only. A production C4 deployment view, hosting topology, identity boundary, network rules, secrets management, backup/recovery, distributed concurrency and operational ownership remain undecided. Those decisions should be made before treating these diagrams as a production architecture.
