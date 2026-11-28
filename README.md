# Enterprise Docs Management

Python project for grounded question answering across PDFs, DOCX documents, spreadsheets, CSV files, and a SQL table. It is designed around incremental source updates, deterministic numeric calculations, and cited answers.

PDF and DOCX parsing and document chunking use LangChain loaders and text splitters behind project-owned adapters. Source versioning, update consistency, and stale-chunk removal remain deterministic application responsibilities.

PDFs pass through a generalized page-aware preprocessing layer before chunking: native extraction, quality gating, selective OCR, deterministic normalization and recurring-noise detection, entropy/corruption checks, bounded OpenAI cleanup for ambiguous spans, validated page-label removal, and post-cleaning verification. Physical page metadata is retained for citations even when printed page numbers are removed from searchable text.

The question-answer RAG flow uses a typed LangGraph workflow. OpenAI provides embeddings, structured semantic routing and validation, and bounded best-match reranking. Deterministic code remains authoritative for calculations, SQL safety, active source versions, and citation existence. The design minimizes latency with fast-path routing, incremental indexing, cached embeddings, filtered candidate sets, and parallel hybrid retrieval.

Pinecone is the selected vector database. Active-version metadata remains authoritative outside Pinecone, and every search is filtered to the currently active source versions. Redis caching is deferred: the first release will expose only a cache protocol, a no-operation implementation, and disabled configuration placeholders. It will not connect to Redis or depend on Redis at runtime.

## Source routing

- Attendance, worked-hours, check-in/out, leave-taken, and leave-request questions use SQLite.
- Policy questions prefer PDF evidence with a `0.90` source-affinity weight.
- Employee-referral questions prefer DOCX evidence.
- Questions combining personal leave usage and policy entitlement use parallel SQLite and PDF branches.

PDF and DOCX use format-specific LangChain loaders, then converge on the same normalization, noise removal, entropy detection, selective OpenAI cleanup, validation, chunking, and embedding layer. OCR is invoked only for PDF pages that fail native extraction quality checks.

## Seed the attendance database

From the project root:

```powershell
python -m enterprise_docs.storage.load_attendance_excel `
  data/generated/employee_attendance_leave_synthetic.xlsx `
  data/generated/enterprise_docs.sqlite3
```

The loader validates the workbook schema and atomically creates and populates `employees`, `attendance`, and `leave_requests` using `src/enterprise_docs/storage/schema.sql`.



The complete product requirements are in [PRD.md](PRD.md).

## Planned package layout

```text
enterprise_docs_management/
├── PRD.md
├── README.md
├── pyproject.toml
├── data/
│   ├── generated/
│   └── watched/
├── src/enterprise_docs/
│   ├── api/
│   ├── ingestion/
│   ├── query/
│   ├── storage/
│   └── synthetic/
└── tests/
```

The current scaffold establishes the product requirements and Python package boundary. Implementation should follow the delivery phases in the PRD.
