# Enterprise Docs Management

Python project for grounded question answering across PDFs, DOCX documents, spreadsheets, CSV files, and a SQL table. It is designed around incremental source updates, deterministic numeric calculations, and cited answers.

PDF and DOCX parsing and document chunking use LangChain loaders and text splitters behind project-owned adapters. Source versioning, update consistency, and stale-chunk removal remain deterministic application responsibilities.

PDFs pass through a generalized page-aware preprocessing layer before chunking: native extraction, quality gating, selective OCR, deterministic normalization and recurring-noise detection, entropy/corruption checks, bounded OpenAI cleanup for ambiguous spans, validated page-label removal, and post-cleaning verification. Physical page metadata is retained for citations even when printed page numbers are removed from searchable text.

The question-answer RAG flow uses a typed LangGraph workflow. OpenAI provides embeddings, structured semantic routing and validation, and bounded best-match reranking. Deterministic code remains authoritative for calculations, SQL safety, active source versions, and citation existence. The design minimizes latency with fast-path routing, incremental indexing, cached embeddings, filtered candidate sets, and parallel hybrid retrieval.

Pinecone is the selected vector database. Active-version metadata remains authoritative outside Pinecone, and every search is filtered to the currently active source versions. Redis caching is deferred: the first release will expose only a cache protocol, a no-operation implementation, and disabled configuration placeholders. It will not connect to Redis or depend on Redis at runtime.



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
