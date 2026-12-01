# C4-style architecture · Mermaid

These views use ordinary Mermaid `flowchart` diagrams with nested system/container/component boundaries. That is the visual style used in the SIMBIOSE architecture overview. The headings preserve the C4 meaning: **L1 context**, **L2 containers**, **L3 backend components**. They describe the current take-home implementation, not a production target.

## L1 · System context

```mermaid
flowchart LR
  MANAGER["👤 Resourcing Manager<br/>asks staffing questions<br/>reviews booking proposals"]

  subgraph SYSTEM["🏛️ Resourcing Assistant · system boundary"]
    direction TB
    ASSISTANT["🤖 Resourcing Assistant<br/>grounded staffing answers<br/>confirmation-gated soft bookings"]
  end

  FOUNDRY["☁️ Azure AI Foundry<br/>gpt-4.1-mini<br/>text-embedding-3-small"]

  MANAGER -->|Web chat · questions / decisions| ASSISTANT
  ASSISTANT -->|Reasoning · semantic embeddings| FOUNDRY

  classDef actor fill:#55585c,stroke:#e2e3e5,stroke-width:1.5px,color:#ffffff
  classDef system fill:#25272a,stroke:#e2e3e5,stroke-width:2px,color:#ffffff
  classDef external fill:#3b3e42,stroke:#c5c7ca,stroke-width:1.5px,color:#ffffff
  class MANAGER actor
  class ASSISTANT system
  class FOUNDRY external
  style SYSTEM fill:#45484c,stroke:#d4d6d8,stroke-width:2px,color:#ffffff
```

The supplied PSA database is copied into local SQLite during setup, so it is shown as an internal data container at L2 rather than a live external system.

## L2 · Containers

```mermaid
flowchart LR
  MANAGER["👤 Resourcing Manager"]
  FOUNDRY["☁️ Azure AI Foundry<br/>chat + embedding deployments"]

  subgraph SYSTEM["🏛️ RESOURCING ASSISTANT · LOCAL SYSTEM"]
    direction LR

    subgraph UX["💬 EXPERIENCE"]
      WEB["🖥️ Chat UI<br/>React · Vite<br/>thread history · tables · SQL · booking card"]
    end

    subgraph BACKEND["⚙️ AGENT BACKEND · ONE PYTHON PROCESS"]
      direction LR
      API["🌐 FastAPI<br/>typed thread/message/confirm API"]
      GRAPH["🧠 LangGraph + DSPy<br/>conditional routing · model steps<br/>pause / resume"]
      API -->|invoke / resume| GRAPH
    end

    subgraph STORAGE["🗄️ LOCAL SQLITE FILES"]
      direction LR
      PSA[("PSA operational copy<br/>source facts + action receipts")]
      CHECKPOINTS[("Graph checkpoints<br/>thread state + pending actions")]
      INDEX[("Semantic index<br/>cached text embeddings")]
    end
  end

  MANAGER -->|Uses| WEB
  WEB -->|HTTP · JSON| API
  GRAPH -->|Read facts · confirmed booking write| PSA
  GRAPH -->|Persist / restore thread| CHECKPOINTS
  GRAPH -->|Read / refresh vectors| INDEX
  GRAPH -->|Chat reasoning · embeddings| FOUNDRY

  classDef actor fill:#55585c,stroke:#e2e3e5,color:#ffffff
  classDef app fill:#292b2f,stroke:#d6d8da,stroke-width:1.5px,color:#ffffff
  classDef data fill:#36393d,stroke:#d6d8da,stroke-width:1.5px,color:#ffffff
  classDef external fill:#3b3e42,stroke:#c5c7ca,stroke-width:1.5px,color:#ffffff
  class MANAGER actor
  class WEB,API,GRAPH app
  class PSA,CHECKPOINTS,INDEX data
  class FOUNDRY external
  style SYSTEM fill:#45484c,stroke:#d4d6d8,stroke-width:2px,color:#ffffff
  style UX fill:#3d4044,stroke:#c4c6c8,color:#ffffff
  style BACKEND fill:#3d4044,stroke:#c4c6c8,color:#ffffff
  style STORAGE fill:#3d4044,stroke:#c4c6c8,color:#ffffff
```

## L3 · Backend components

```mermaid
flowchart LR
  WEB["🖥️ React chat<br/>external client"]
  FOUNDRY["☁️ Azure AI Foundry<br/>chat + embeddings"]

  subgraph BACKEND["⚙️ PYTHON API + AGENT CONTAINER"]
    direction LR
    API["🌐 Thread API<br/>FastAPI + Pydantic"]
    GRAPH["🧠 Conversation graph<br/>LangGraph · conditional edges · SQLite checkpointer"]
    API -->|messages · history · decisions| GRAPH

    subgraph ROUTES["🧩 GRAPH ROUTES / COMPONENTS"]
      direction LR
      MODEL["🗣️ DSPy model steps<br/>interpret · plan search · assess evidence"]
      FACTS["📊 Structured query service<br/>fixed SQL · bound parameters"]
      SEMANTIC["🔎 Semantic retrieval<br/>embedding search · source verification"]
      BOOKING["✅ Booking action<br/>validate · interrupt · confirm / reject"]
    end

    GRAPH --> MODEL
    GRAPH --> FACTS
    GRAPH --> SEMANTIC
    GRAPH --> BOOKING
  end

  subgraph DATA["🗄️ SQLITE DATA FILES · SEPARATE RESPONSIBILITIES"]
    direction LR
    PSA[("Operational PSA<br/>source tables + receipts")]
    STATE[("Checkpoints<br/>conversation state")]
    VECTORS[("Semantic index<br/>cached embeddings")]
  end

  WEB -->|HTTP · JSON| API
  GRAPH -->|persist / resume| STATE
  FACTS -->|parameterized reads| PSA
  SEMANTIC -->|retrieve / verify| VECTORS
  SEMANTIC -->|join verified facts| PSA
  BOOKING -->|confirmed insert only| PSA
  MODEL -->|reasoning calls| FOUNDRY
  SEMANTIC -->|embedding calls| FOUNDRY

  classDef app fill:#292b2f,stroke:#d6d8da,stroke-width:1.5px,color:#ffffff
  classDef data fill:#36393d,stroke:#d6d8da,stroke-width:1.5px,color:#ffffff
  classDef external fill:#3b3e42,stroke:#c5c7ca,stroke-width:1.5px,color:#ffffff
  class WEB,FOUNDRY external
  class API,GRAPH,MODEL,FACTS,SEMANTIC,BOOKING app
  class PSA,STATE,VECTORS data
  style BACKEND fill:#45484c,stroke:#d4d6d8,stroke-width:2px,color:#ffffff
  style ROUTES fill:#3d4044,stroke:#c4c6c8,color:#ffffff
  style DATA fill:#3d4044,stroke:#c4c6c8,color:#ffffff
```

## Boundary and production scope

The C4 levels above are a take-home **as-built** model. A production deployment view still needs decisions about hosting, identity, network rules, secrets, recovery, distributed concurrency and operational ownership. The README's separate flow diagram shows the end-user request and booking-confirmation path.
