# Enterprise Docs Management — Architecture Diagrams

Companion to [HLD.md](HLD.md) and [LLD.md](LLD.md). Requirements are defined in [PRD.md](PRD.md).

Legend: solid arrows = synchronous or primary data flow; dashed arrows = asynchronous, background, or metadata-only flow. Redis is shown only as a deferred boundary and is not part of the phase-one runtime.

## 1. System context

```mermaid
flowchart LR
    Admin([Content administrator]) -->|saves / edits / deletes files| Watch[(Watched folder)]
    Admin -->|reads ingestion status| API
    Emp([Employee]) -->|policy and lookup questions| API
    Ana([Analyst]) -->|numeric questions| API
    Eval([Evaluator]) -->|labelled test suites| API

    subgraph System [Enterprise Docs Management — local-first Python service]
        API[FastAPI application]
        Core[Ingestion and query core]
    end

    API --> Core
    Core --> OpenAI[(OpenAI API<br/>LLM, embeddings,<br/>routing, validation, rerank)]
    Core --> Pinecone[(Pinecone serverless<br/>vector index)]
    Core --> SQLite[(SQLite<br/>metadata + business tables)]
    Watch -.->|file events| Core
    Redis[(Redis — deferred)]:::deferred -.- Core

    classDef deferred stroke-dasharray: 4 4,fill:#f5f5f5,color:#666;
```

## 2. Container view

```mermaid
flowchart TB
    subgraph Inputs
        WF[Watched folder<br/>PDF, DOCX, XLSX, CSV]
        XLS[Attendance / leave workbook<br/>employee_attendance_leave_synthetic.xlsx]
        SQLSRC[Source SQL table<br/>customers]
    end

    subgraph Ingestion [Ingestion plane]
        WATCH[File watcher<br/>watchdog + stability check]
        CLASS[Source classifier<br/>source_id, type, hash]
        DOCP[DocumentProcessor<br/>PDF / DOCX → NormalizedDocument]
        TAB[Tabular loader<br/>typed DataFrames]
        SEED[Workbook loader<br/>validated, transactional]
        POLL[SQL watermark poller]
        CHUNK[LangChain RecursiveCharacterTextSplitter]
        EMB[Embedding service<br/>checksum-keyed reuse]
        SUPER[Source version supervisor<br/>per-source lock, staging, activation]
    end

    subgraph Query [Query plane]
        API2[FastAPI routes]
        GRAPH[LangGraph QA workflow]
        ROUTE[Route resolver<br/>deterministic rules → OpenAI router]
        POLICY[Topic-to-source policy<br/>PDF 0.90 affinity]
        RET[Document retrieval<br/>Pinecone + lexical + rerank]
        CALC[Calculation engine<br/>pandas plans]
        SQLX[Read-only SQL executor<br/>allow-list + validator]
        GEN[Grounded answer composer]
        VAL[Validators<br/>OpenAI semantic + deterministic]
    end

    subgraph Stores [Storage plane]
        META[(Metadata DB<br/>sources, source_versions,<br/>ingestion_events, answer_traces)]
        BIZ[(Business DB<br/>employees, attendance,<br/>leave_requests, customers)]
        VEC[(Pinecone<br/>active + superseded vectors)]
        CACHE[CacheStore<br/>NoOpCacheStore]
    end

    subgraph External [External providers]
        OAI[OpenAI]
        PC[Pinecone]
    end

    WF --> WATCH --> CLASS
    CLASS -->|PDF / DOCX| DOCP --> CHUNK --> EMB
    CLASS -->|XLSX / CSV| TAB
    XLS --> SEED --> BIZ
    SQLSRC --> POLL --> BIZ
    POLL -.-> META
    EMB --> OAI
    EMB --> SUPER
    TAB --> SUPER
    DOCP -.->|cleanup, bounded| OAI
    SUPER -->|upsert + verify| VEC
    SUPER -->|activate / tombstone| META
    VEC --- PC

    API2 --> GRAPH --> ROUTE
    ROUTE --> POLICY
    POLICY --> RET
    POLICY --> CALC
    POLICY --> SQLX
    RET --> VEC
    RET --> META
    CALC --> META
    SQLX --> BIZ
    RET --> GEN
    CALC --> GEN
    SQLX --> GEN
    GEN --> VAL --> API2
    VAL -.-> META
    GRAPH -.->|traces| META
    ROUTE -.-> OAI
    VAL -.-> OAI
    RET -.-> CACHE
```

## 3. Ingestion sequence (create or modify a PDF)

```mermaid
sequenceDiagram
    autonumber
    participant FS as Watched folder
    participant W as File watcher
    participant S as Source supervisor
    participant P as DocumentProcessor
    participant O as OpenAI
    participant C as Chunker
    participant E as Embedding service
    participant V as Pinecone
    participant M as Metadata DB

    FS->>W: create / modify event
    W->>W: debounce + stability check
    W->>S: stable file (path, size, hash)
    S->>M: lock source_id, check content_hash
    alt hash unchanged
        S-->>M: record duplicate event, stop
    else new content
        S->>P: process(file)
        P->>P: native extract + quality gate
        P->>P: selective OCR (only failed pages)
        P->>P: normalize, noise removal, entropy
        opt ambiguous spans only
            P->>O: bounded cleanup (structured output)
            O-->>P: cleaned_text, removed_spans
            P->>P: protected-number and schema validation
        end
        P-->>S: NormalizedDocument (validated)
        S->>C: chunk(NormalizedDocument)
        C-->>S: chunks
        S->>E: embed(chunks not in checksum cache)
        E->>O: embeddings
        E-->>S: vectors
        S->>V: upsert(version v2) and verify count
        S->>M: BEGIN; activate v2; deactivate v1; COMMIT
        S-->>V: async delete v1 vectors
        S->>M: ingestion_event (latency_ms)
    end