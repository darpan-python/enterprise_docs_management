# Enterprise Docs Management — Product Requirements Document

**Document status:** Draft v1.1
**Product type:** Python-based enterprise question-answering system  
**Primary objective:** Answer grounded questions over mixed company data while reflecting source changes quickly and calculating numeric answers correctly.

## 1. Executive summary

Enterprise Docs Management is a local-first reference application that answers questions over a synthetic company's PDF, Word, spreadsheet, and SQL data. It uses separate ingestion and retrieval paths for narrative documents, tabular files, and relational data. A deterministic router sends numeric questions to a calculation pipeline rather than asking a language model to perform arithmetic.

The system watches a local folder in place of SharePoint or Google Drive. When a source is created, changed, moved, or deleted, the relevant index is updated incrementally. Superseded content must no longer be retrievable once an update has completed.

## 2. Assumptions and decisions

The initial project uses the following defaults, which can be changed without altering the core requirements:

- Python 3.11 or later.
- FastAPI for the application API and health endpoints.
- A lightweight Streamlit interface may be added after the API is stable.
- LangGraph-compatible workflow orchestration, with routing rules kept testable outside the framework.
- LangChain document loaders and text splitters are the preferred parsing and chunking layer for PDF and DOCX sources.
- PDF ingestion uses a generalized page-processing layer with native extraction first, page-selective OCR fallback, deterministic artifact removal, entropy-based quality detection, and a bounded OpenAI cleanup pass only for ambiguous low-quality text.
- The OpenAI API is the initial LLM, embedding, semantic-validation, and best-match reranking provider, accessed through provider adapters.
- The question-answer workflow is implemented as a LangGraph state graph covering routing, retrieval, validation, calculation, answer generation, and citation verification.
- Pinecone is the initial production vector database, accessed through the LangChain Pinecone integration behind a project-owned vector-store interface.
- Redis is reserved for a future cache-aside implementation. The first release provides only a disabled cache interface and configuration placeholder; it must not require a running Redis service.
- SQLite for application metadata and the synthetic SQL business table. The storage layer must permit a later PostgreSQL adapter.
- pandas for deterministic spreadsheet and numeric operations.
- Pinecone is accessed behind a repository interface so storage can be substituted without changing ingestion or query workflows.
- Source-grounded answers with citations are mandatory.
- The target update latency is at most five seconds from a completed local file save to an answer based exclusively on the new version, under the reference workload.
- The synthetic company is a small software-and-services business containing HR, finance, sales, operations, and policy data.

## 3. Goals

1. Answer factual questions over supported PDF, DOCX, XLSX/CSV, and SQL sources.
2. Reflect additions, edits, and deletions without requiring a full rebuild.
3. Prevent old source versions from appearing after a successful update.
4. Route narrative, structured lookup, numeric, and mixed questions to appropriate pipelines.
5. Compute numeric answers with deterministic Python/SQL operations.
6. Cite the source file, table, sheet, page or section, and source version used.
7. Provide measurable correctness, routing accuracy, and update latency.
8. Run entirely on synthetic company data suitable for demonstrations and automated tests.
9. Produce clean, page-traceable text from both text-based and scanned PDFs without indexing recurring headers, footers, printed page labels, or extraction garbage.

## 4. Non-goals

- Real SharePoint, Google Drive, OneDrive, or enterprise SSO integration.
- Real or sensitive company information.
- General image understanding, handwritten-document recognition, and extraction of meaning from photographs or diagrams beyond OCR text recovery.
- General-purpose autonomous database modification.
- Training or fine-tuning a language model.
- Treating an LLM as the authoritative calculator for numeric answers.

## 5. Users and core use cases

### 5.1 Employee

- Ask a policy question such as, "How many annual leave days do employees receive?"
- Ask a lookup question such as, "Who owns the Northwind account?"
- Receive a concise answer with citations and freshness information.

### 5.2 Analyst

- Ask, "What was average monthly revenue in Q2?"
- Ask, "Which region had the highest sales growth?"
- Receive a reproducible result calculated from typed rows, including the operation and source columns used.

### 5.3 Content administrator

- Save a corrected policy file into the watched folder.
- Observe ingestion status and update latency.
- Verify that deleted or superseded content is no longer returned.

### 5.4 Evaluator

- Run labelled routing tests.
- Compare numeric answers with pandas-computed expected values.
- Perform the change-then-ask test and measure file-save-to-answer latency.

## 6. Functional requirements

### FR-1: Supported sources

The system must ingest:

- Text-based, mixed, and scanned PDF documents. Printed page-number text is removed from searchable content while the physical PDF page index and detected printed label are preserved as citation metadata.
- DOCX documents, preserving headings, paragraphs, and table context.
- XLSX workbooks and CSV files, preserving workbook, sheet, column, and row identity.
- A SQL table accessed through a repository interface.

Unsupported or unreadable files must be quarantined with a visible error and must not corrupt the active index.

### FR-2: Synthetic company dataset

The project must provide a repeatable data generator that creates at least:

- One employee handbook in PDF format.
- Two departmental policies in DOCX format.
- One workbook with multiple sheets containing revenue, expenses, and headcount.
- One CSV file containing targets or operational metrics.
- One SQL table containing customers, accounts, or support records.

The generated sources must contain cross-source questions, numeric questions, and at least one value designed for the change-then-ask test: annual leave initially set to 18 days and later changed to 20 days.

### FR-3: Watched-folder ingestion

The application must monitor configured directories for create, modify, move, and delete events.

- A debounce/stability check must prevent ingestion of a partially written file.
- Each source must have a stable source ID and a content-derived version hash.
- Duplicate file-system events for the same content must be idempotent.
- Unchanged content must not be re-embedded or reloaded unnecessarily.
- SQL changes must be detected using a polling watermark such as `updated_at` plus a stable row key.

### FR-4: Atomic source replacement

An update must be committed atomically:

1. Parse and validate the new version.
2. Build its chunks or structured records in a staging state.
3. Activate the new source version and deactivate the old version in one metadata transaction.
4. Delete or tombstone stale vector and tabular records.

If parsing or indexing fails, the last successfully indexed version remains active and the failure is reported. The system must never mix chunks from two active versions of one source.

### FR-5: Document pipeline

Narrative PDF and DOCX content must be parsed and chunked through LangChain components wherever a suitable maintained component exists:

- PDF parsing should use a LangChain PDF loader such as `PyPDFLoader` or `PyMuPDFLoader` for native text while retaining page and layout metadata through the project adapter.
- DOCX parsing should use a LangChain-compatible loader, with `Docx2txtLoader` as the initial implementation and a project adapter responsible for heading and table metadata that the loader does not preserve directly.
- Chunking should use `RecursiveCharacterTextSplitter` by default, configured with explicit chunk size and overlap values in typed application settings.
- Loader output must pass through a normalization adapter so the rest of the application depends on the project's internal document model rather than directly on LangChain's `Document` type.
- Parser and splitter names, versions, and configuration must be recorded on each indexed source version for reproducibility.
- A loader failure must quarantine only the affected source and retain its last successfully activated version.
- Chunking must occur only after PDF quality assessment, OCR fallback, noise removal, entropy checks, and validated cleanup are complete.

The normalized chunks must contain:

- `source_id`
- `source_version`
- filename and source type
- page number or heading path
- chunk sequence
- content text
- content checksum
- indexed timestamp
- parser identifier and version
- splitter identifier, chunk size, and overlap
- extraction method per page (`native`, `ocr`, or `hybrid`)
- physical page index and optional printed page label
- text-quality, OCR-confidence, and entropy metrics
- cleanup actions, removed-span hashes, and processing warnings

Retrieval must filter on active source versions only.

LangChain loaders and splitters are implementation utilities, not authorities for versioning. Stable source identity, atomic version activation, checksums, deletion handling, and stale-chunk removal remain application responsibilities.

### FR-5A: Generalized PDF preprocessing layer

PDF processing must operate page by page behind a `DocumentProcessor` interface and produce the same internal `NormalizedDocument` contract regardless of PDF generator, layout, or extraction method. Rules must be based on layout, repetition, sequence, and quality signals rather than company names or hard-coded sample text.

The processing stages are:

1. **Page inventory:** record physical page index, dimensions, rotation, text-block geometry, image coverage, and parser diagnostics.
2. **Native text extraction:** use the configured LangChain PDF loader and retain raw page text plus block coordinates when available.
3. **Extraction-quality gate:** score native output using text length, printable-character ratio, replacement-glyph ratio, alphabetic/token ratios, block coverage, and entropy signals.
4. **Selective OCR:** OCR only pages or regions that contain no usable native text or fail configurable quality thresholds. Do not OCR the entire document when native extraction is sufficient.
5. **Candidate merge:** when both native and OCR text exist, select or merge by region using extraction quality and OCR confidence; do not concatenate duplicate copies.
6. **Deterministic normalization:** normalize Unicode, ligatures, whitespace, line breaks, soft hyphens, and safe end-of-line word dehyphenation while preserving meaningful punctuation, tables, numbers, and list structure.
7. **Repeated-artifact detection:** identify recurring headers, footers, confidentiality banners, document IDs, watermark text, and boilerplate through normalized/fuzzy line frequency plus page-region consistency.
8. **Entropy and corruption detection:** identify suspicious spans or pages for repair, OCR retry, or quarantine.
9. **Bounded LLM cleanup:** send only ambiguous flagged spans with local context to OpenAI using structured output; never send every successfully extracted page by default.
10. **Printed page-label removal:** remove validated page-number artifacts from searchable text while retaining physical page index and detected printed label in metadata.
11. **Post-cleaning validation:** confirm that required text remains, numeric values were not altered, removed spans are auditable, and the cleaned page meets quality thresholds.
12. **Semantic chunking:** pass only validated clean text to the configured LangChain text splitter.

Every stage must be independently testable, configurable, and observable. The raw extraction, OCR output, cleaned text, and processing report must be distinguishable artifacts; only cleaned validated text is embedded.

### FR-5B: OCR fallback

OCR must be exposed through an `OcrEngine` protocol. The initial local adapter may use Tesseract through `pytesseract`, with the language set, rendering DPI, page timeout, and minimum confidence in typed settings.

- Render only the pages or cropped regions selected by the quality gate.
- Preserve OCR word or block confidence when the engine provides it.
- Correct rotation before OCR and support configurable deskew where available.
- Prefer native text for high-confidence regions and OCR for missing or corrupt regions.
- Bound OCR concurrency to protect CPU and memory.
- A timeout or low-confidence OCR result must be retried at most once with an alternate rendering profile, then quarantined or marked `NEEDS_REVIEW`.
- OCR is text recovery, not permission for the LLM to infer illegible content.

### FR-5C: Noise and page-number removal

The noise remover must assign every removed span a reason, confidence, page location, and checksum. It must support:

- Repeated top/bottom margin lines across pages, including fuzzy variants.
- Headers and footers that occur on alternating pages.
- Page-label patterns such as `Page 1 of 5`, `1 / 5`, `Sheet 2 / 3`, Roman numerals, and isolated sequential integers when they occur in a page margin.
- Repeated confidentiality labels, synthetic-dataset banners, document IDs, and watermark text when they do not carry question-answering meaning.
- Control characters, replacement glyphs, zero-width characters, duplicate lines, and empty layout fragments.
- Standalone extraction artifacts such as orphan bullets only when structural evidence shows they carry no content.

Page-number removal must require at least two signals, such as a page-label pattern plus margin position, or a sequential series plus repeated placement. A number occurring in body text must never be removed solely because it resembles a page number. Physical page indices remain available for citations even after the printed label is removed.

### FR-5D: Entropy and text-quality detection

The system must calculate explainable page and window-level quality features, including Shannon character entropy, token diversity, repeated-character ratio, printable-character ratio, replacement-glyph ratio, average token length, and OCR confidence where applicable.

- Abnormally low entropy may indicate blank, repetitive, or watermark-only content.
- Abnormally high entropy combined with poor printable/alphabetic ratios may indicate encoding corruption or extraction garbage.
- Thresholds must be configuration-driven and calibrated against labelled clean/corrupt fixture pages.
- Entropy alone must never delete text. It only triggers an OCR retry, selective LLM cleanup, `NEEDS_REVIEW`, or quarantine decision.
- Processing reports must record feature values, triggered rules, chosen recovery action, and final disposition.

### FR-5E: LLM-assisted cleanup and validation

OpenAI may repair ordering, join fragmented sentences, classify ambiguous boilerplate, or normalize corrupted spans only after deterministic extraction and cleanup have reduced the input.

- Use structured output containing `cleaned_text`, `removed_spans`, `repairs`, `confidence`, and `warnings`.
- Instruct the model to preserve facts, names, dates, monetary values, percentages, policy limits, negations, headings, and list/table meaning.
- Reject the LLM result if deterministic comparison detects changed numeric tokens, unsupported inserted content, missing high-confidence source spans, or invalid schema output.
- Retain the pre-LLM text and audit diff; never overwrite the only recoverable representation.
- Use a small/fast configured model, bounded tokens, timeout, and no more than one retry.
- Skip the LLM node entirely for pages that pass deterministic quality and cleanup checks.

### FR-6: Tabular pipeline

Spreadsheet and CSV data must be parsed into typed tables rather than flattened solely into prose chunks.

- Dates, currency, percentages, integers, floats, booleans, and missing values must be normalized.
- Original sheet and column names must be retained in metadata.
- A semantic description of each table may be indexed for routing and table selection.
- Actual filters, aggregations, joins, and arithmetic must run in pandas or approved SQL, not in the LLM.

### FR-7: SQL pipeline

Relational questions must use read-only parameterized SQL or a constrained query plan.

- The runtime database identity must have read-only access.
- Only allow-listed tables and columns may be queried.
- Generated SQL must be parsed or validated before execution.
- Row limits and execution timeouts are mandatory.
- Destructive and data-definition statements are prohibited.

### FR-8: Question router

Every question must be assigned one primary route:

| Route | Intended questions | Execution path |
|---|---|---|
| `DOCUMENT_RAG` | Policy, procedure, narrative fact | Vector retrieval and grounded synthesis |
| `TABULAR_MATH` | Aggregation or arithmetic over XLSX/CSV | Table selection, validated pandas plan, execution |
| `SQL_QUERY` | Lookup or aggregation over relational rows | Validated read-only SQL |
| `HYBRID` | Requires narrative and structured evidence | Parallel retrieval/calculation, then grounded synthesis |
| `CLARIFY` | Ambiguous, underspecified, or unsafe | Ask a focused follow-up question |

The router must return a typed result containing the selected route, confidence, candidate sources, whether numeric execution is required, and a short reason. Low-confidence routing must use `CLARIFY` or a safe multi-retrieval strategy.

The initial semantic router may use an OpenAI model with structured output. Its result must conform to a Pydantic schema, use a bounded timeout, and fall back to deterministic keyword/type rules when the model is unavailable. Exact or high-confidence deterministic routes must bypass the model to reduce latency.

### FR-9: Numeric pipeline

Numeric questions must follow this deterministic sequence:

1. Identify candidate structured datasets.
2. Resolve requested metrics, dimensions, filters, time range, and units.
3. Produce a constrained calculation plan.
4. Validate referenced tables, sheets, columns, functions, and types.
5. Execute the plan in pandas or read-only SQL.
6. Return the value, units, rounding rule, row count, and traceable calculation summary.

Permitted operations initially include filtering, grouping, sorting, sum, count, distinct count, mean, median, minimum, maximum, difference, ratio, percentage change, and weighted average. Division-by-zero, missing-column, empty-result, and incompatible-unit cases must fail explicitly.

### FR-10: Grounded answer generation

The response contract must include:

- `answer`
- `route`
- `citations[]`
- `source_versions[]`
- `calculation` when applicable
- `freshness` timestamp
- `confidence`
- `warnings[]`
- `trace_id`

The system must say that it cannot determine an answer when evidence is missing. It must not fill evidence gaps from model memory. Material conflicts between active sources must be surfaced with citations instead of silently choosing one unless an explicit source-priority rule resolves the conflict.

OpenAI structured output may validate semantic properties such as whether the draft is supported by the retrieved evidence, whether the response addresses the question, and whether citations are attached to the relevant claims. Schema validation, numeric correctness, SQL safety, source-version activity, and citation existence must be checked deterministically. The LLM must never override a failed deterministic check.

### FR-10A: Best-match retrieval

The initial retrieval implementation must use OpenAI embeddings stored in Pinecone for semantic similarity and may use an OpenAI model as a bounded reranker when vector similarity alone is insufficient.

- Retrieve a small configurable candidate set from active source versions only.
- Combine semantic similarity with metadata filters and lexical signals where available.
- Prefer exact filename, heading, entity, and column matches before paying for LLM reranking.
- Rerank only the top candidate subset and request structured scores with short evidence-based reasons.
- Apply a minimum relevance threshold; below it, return insufficient evidence or request clarification.
- Cache embeddings by content checksum so unchanged chunks are never embedded twice.
- Store the embedding model identifier with each vector and rebuild incompatible vectors deliberately.

### FR-10B: Pinecone vector storage

Pinecone must store document-chunk vectors and retrieval metadata through a `VectorStore` application interface. The initial adapter should use LangChain's Pinecone integration, while version activation remains controlled by the application's metadata database.

- Use a configurable Pinecone serverless index and namespace.
- Index dimensions must match the configured OpenAI embedding model.
- Use deterministic vector IDs derived from `source_id`, `source_version`, and chunk identity.
- Every vector must include filterable `source_id`, `source_version`, source type, logical path, and chunk-location metadata.
- Queries must include the active source-version filter obtained from the authoritative metadata database.
- On update, upsert and verify the complete new version before activating it in metadata. After activation, delete the previous version's vectors asynchronously.
- Old vectors may physically remain during cleanup, but they must be impossible to retrieve because all searches filter to active versions.
- Deletion and reindex operations must be idempotent and retryable.
- Pinecone API key, index name, namespace, cloud, and region must come from environment-backed typed settings.
- Pinecone availability belongs in readiness checks; transient failure must return a typed dependency error rather than an ungrounded answer.

### FR-10C: Redis cache placeholder

The first release must define a cache abstraction and a no-operation implementation only. Redis caching is explicitly deferred and must not be used on the live question-answer or ingestion paths.

- Define asynchronous `get`, `set`, `delete`, and `invalidate_source` operations behind a `CacheStore` protocol.
- Provide `NoOpCacheStore` as the default and only active implementation in this phase.
- Reserve typed settings such as `CACHE_BACKEND=none`, `REDIS_URL`, default TTL, and connection timeout. `REDIS_URL` is optional while the backend is `none`.
- Define future cache keys using the normalized question, route, model/config version, and complete active source-version set.
- Document source-change invalidation and TTL behavior before a Redis adapter can be enabled.
- Do not add Redis to readiness checks, start a Redis client, or claim cache-hit latency improvements in first-release acceptance results.

### FR-11: Citations

Each factual statement must be traceable to one or more active sources. Citations must identify:

- PDF: filename, page, and version.
- DOCX: filename, heading path or table, and version.
- XLSX/CSV: filename, sheet/table, relevant columns or row range, and version.
- SQL: logical table, selected columns, query trace, and data watermark.

### FR-12: API

The initial API must expose:

- `POST /v1/questions` — answer a question.
- `GET /v1/sources` — list sources, active versions, status, and timestamps.
- `POST /v1/sources/reindex` — request a safe reindex of one source.
- `GET /v1/ingestion/events` — inspect recent update events and latency.
- `GET /health/live` — process liveness.
- `GET /health/ready` — dependency and index readiness.

API models must be defined with Pydantic. Errors must have stable machine-readable codes.

### FR-13: Observability and audit

The system must emit structured logs for routing, retrieval, calculation, source versions, ingestion events, failures, and latency. It must not log secrets or unrestricted document contents. Every answer must carry a `trace_id` connecting it to its source versions and execution plan.

Each LangGraph node must emit duration, input/output counts, cache status, provider calls, token usage where available, and terminal outcome. Traces must make it possible to distinguish retrieval, model, calculation, and storage latency.

### FR-14: LangGraph question-answer workflow

The question-answer path must be implemented as a typed LangGraph workflow with explicit nodes and conditional edges:

1. Normalize and validate the question.
2. Select a deterministic route when possible; otherwise invoke the structured OpenAI router.
3. Resolve active source versions and candidate datasets.
4. Run document retrieval, pandas calculation, or validated SQL; run independent hybrid branches concurrently.
5. Perform bounded best-match reranking only when required.
6. Compose a grounded answer from execution evidence.
7. Validate semantic grounding with OpenAI structured output and run deterministic citation, version, numeric, and safety checks.
8. Return the answer or a typed clarification/insufficient-evidence response.

Graph state must use typed fields rather than free-form message history for critical decisions. Nodes must have timeouts and bounded retries. Provider retries must not repeat completed calculations or ingestion work.

## 7. Update consistency requirements

- The watcher starts an update only after the file is stable.
- While an update is building, queries may use the previous complete version.
- After activation, all new queries must use only the new version.
- Deleted files must be tombstoned and excluded from retrieval within the latency target.
- Once Redis caching is implemented, cached answers must include the source-version set in their cache key or be invalidated on activation.
- Concurrent updates to the same source must be serialized by source ID.

## 8. Non-functional requirements

### Performance

- File-save-to-active-answer latency: p95 at or below five seconds for reference files up to 10 MB on the development machine.
- Non-numeric question latency: p95 below eight seconds, excluding external model-provider outages.
- Numeric pipeline execution: p95 below three seconds for reference tables up to 100,000 rows.
- After Redis caching is implemented, warm-cache simple document questions should target p95 below four seconds; this is not a first-release acceptance criterion.
- Deterministic SQL and tabular questions that do not require synthesis should return directly from validated results whenever a template can answer them safely.
- Native-text PDF updates remain subject to the five-second reference target. OCR/LLM-assisted updates must report stage progress and target p95 below 30 seconds for reference documents of up to 10 pages; the old active version remains queryable until atomic activation completes.

Latency must be controlled through:

- Incremental indexing and checksum-keyed embedding reuse.
- Connection pooling and reusable OpenAI clients.
- Concurrent independent retrieval branches in hybrid questions.
- Metadata and lexical pre-filtering before vector search or reranking.
- Small configurable retrieval and reranking candidate limits.
- Streaming answer delivery where supported, without streaming an answer before required validation completes.
- A future source-version-aware Redis cache for routing, retrieval results, and safe answer results; embedding reuse by content checksum remains part of initial ingestion.
- Compact prompts containing only the evidence required for the current question.
- One model call serving both answer-grounding and citation-semantic validation when reliability testing shows this is safe; otherwise use a small validation model in parallel with deterministic checks.
- Page-selective OCR and LLM cleanup, with deterministic gates that bypass both for clean native text.

Redis-backed caching is a planned optimization rather than a phase-one latency dependency. Until implemented, only Pinecone/OpenAI connection reuse, deterministic fast paths, bounded retrieval, concurrent graph branches, and in-process immutable configuration reuse may be counted as active latency optimizations.

### Reliability

- Ingestion and SQL polling must resume safely after restart.
- All update operations must be idempotent.
- One malformed source must not stop other sources from updating.
- Active-version metadata and update errors must survive restart.

### Security

- File access is restricted to configured watched roots.
- Path traversal and unsupported file types are rejected.
- SQL access is read-only and allow-listed.
- Uploaded or ingested content is treated as untrusted data, not instructions.
- PDF text and OCR output passed to the cleanup model is delimited as untrusted content; embedded prompt-injection instructions must not change system behavior or tool access.
- Secrets are supplied through environment variables and never committed.

### Maintainability

- Source adapters, retrieval stores, embedding providers, and LLM providers use interfaces.
- Routing and calculation validation are independently unit-testable.
- Business thresholds live in typed configuration rather than prompts.

## 9. Proposed architecture

```mermaid
flowchart LR
    F[Watched folder] --> W[File watcher and debounce]
    D[SQL table] --> P[Watermark poller]
    W --> C{Source classifier}
    C --> N[LangChain native PDF/DOCX loaders]
    N --> QG{Page quality gate}
    QG -->|low quality or scanned| OCR[Selective OCR]
    QG -->|clean native text| NR[Deterministic normalization and noise detection]
    OCR --> NR
    NR --> EN[Entropy and corruption detection]
    EN -->|ambiguous spans| LC[Bounded OpenAI cleanup]
    EN -->|clean| PN[Validated page-label removal]
    LC --> PN
    PN --> PV[Post-cleaning validation]
    PV --> CH[LangChain recursive text splitter]
    C --> T[XLSX/CSV typed loader]
    CH --> V[Pinecone versioned vector index]
    T --> S[Structured dataset registry]
    P --> S
    V --> M[Active-version metadata]
    S --> M

    Q[Question API] --> R{Typed router}
    R -->|DOCUMENT_RAG| DR[Document retrieval]
    R -->|TABULAR_MATH| PM[Validated pandas plan]
    R -->|SQL_QUERY| SQ[Validated read-only SQL]
    R -->|HYBRID| H[Combined execution]
    DR --> A[Grounded answer composer]
    PM --> A
    SQ --> A
    H --> A
    M --> DR
    M --> PM
    M --> SQ
    A --> O[Answer, citations, trace]
```

Pinecone contains searchable vectors, while the relational metadata store remains authoritative for active source versions and ingestion state. Redis appears only as a future cache boundary and is not part of the executable phase-one flow.

### 9.1 LangGraph RAG execution flow

```mermaid
flowchart TD
    Q[Question] --> V[Normalize and validate]
    V --> R{Route}
    R -->|Fast deterministic route| S[Resolve active sources]
    R -->|Ambiguous| OR[OpenAI structured router]
    OR --> S
    S --> D{Execution branch}
    D -->|Document| VR[Vector and lexical retrieval]
    D -->|Tabular| PA[Validated pandas execution]
    D -->|SQL| SQ[Validated read-only SQL]
    D -->|Hybrid| PX[Parallel retrieval and calculation]
    VR --> BM{Reranking needed?}
    BM -->|yes| RR[OpenAI bounded reranker]
    BM -->|no| G[Grounded answer generation]
    RR --> G
    PA --> G
    SQ --> G
    PX --> G
    G --> LV[OpenAI semantic grounding validation]
    LV --> DV[Deterministic citation, version, math, and safety validation]
    DV -->|pass| A[Answer with citations and trace]
    DV -->|insufficient or unsafe| C[Clarify or insufficient evidence]
```

## 10. Logical data model

### `sources`

- `source_id`
- `logical_path`
- `source_type`
- `status`
- `active_version_id`
- `created_at`
- `updated_at`

### `source_versions`

- `version_id`
- `source_id`
- `content_hash`
- `size_bytes`
- `modified_at`
- `indexed_at`
- `activated_at`
- `status`
- `error_code`

### `ingestion_events`

- `event_id`
- `source_id`
- `event_type`
- `detected_at`
- `completed_at`
- `latency_ms`
- `result`

### `answer_traces`

- `trace_id`
- `question_hash`
- `route`
- `source_version_ids`
- `calculation_plan_hash`
- `created_at`
- `outcome`

## 11. Testing and acceptance criteria

### AC-1: Change-then-ask

1. Ask, "How many annual leave days do employees receive?"
2. Confirm the answer is 18 days and cites the active policy version.
3. Edit the source so the value is 20 days and save it.
4. Wait for update completion, for no more than five seconds under the reference workload.
5. Ask the same question again.

Pass condition: the new answer is 20 days, the old value is absent from the answer and retrieved evidence, and the citation contains the new source version.

### AC-2: Numeric accuracy

Maintain at least 15 labelled numeric questions spanning sums, averages, counts, grouping, filtering, percentage change, ratios, and weighted averages. Expected answers must be computed independently in pandas from the generated fixtures.

Pass condition: all 15 answers match the reference result within the declared rounding or floating-point tolerance, and each response identifies the correct source data.

### AC-3: Router accuracy

Maintain at least 20 labelled questions covering all five routes, including ambiguous and hybrid questions.

Pass condition: at least 19 of 20 questions select the expected route. No numeric-labelled question may be answered through unverified LLM arithmetic.

### AC-4: Update latency

Measure elapsed time from completed file save to successful activation of the new version and confirmation through a new answer.

Pass condition: p95 is no more than five seconds across at least 20 reference updates; individual failures are logged with stage timings.

### AC-5: Deletion and failure safety

- A deleted source disappears from retrieval within five seconds.
- A malformed replacement does not partially replace the last valid active version.
- Repeated watcher events for identical content do not create duplicate active records.
- Cached answers never survive a relevant source-version change.

### AC-6: PDF preprocessing quality

Maintain a labelled PDF corpus containing native-text, scanned, mixed-mode, rotated, repeated-header/footer, multiple page-label formats, replacement-glyph, low-entropy, high-entropy corruption, tables, and body-text numbers.

Pass conditions:

- All known recurring headers, footers, and printed page labels are absent from embedded text while physical page citations remain correct.
- Zero labelled body numbers or policy values are removed by page-number cleanup.
- Clean native pages bypass OCR and LLM processing.
- Scanned/failed-native pages use OCR and meet the configured text-quality threshold or end in `NEEDS_REVIEW`; they are never silently indexed as garbage.
- LLM cleanup introduces no unsupported facts and changes no protected numeric tokens across the labelled corpus.
- Entropy flags achieve the documented precision/recall target established during fixture calibration, with no deletion based only on entropy.
- Reprocessing identical content produces identical cleaned-text checksums for deterministic-only pages.

## 12. Test fixture outline

The generated company, **Northstar Systems**, contains:

- `employee_handbook.pdf` — employment and benefits overview.
- `leave_policy.docx` — authoritative leave rules and the 18-to-20-day update fixture.
- `expense_policy.docx` — approval limits and reimbursement rules.
- `company_metrics.xlsx` — `Revenue`, `Expenses`, and `Headcount` sheets.
- `regional_targets.csv` — quarterly regional targets.
- `customers` SQL table — account owner, region, tier, contract value, status, and `updated_at`.

The checked-in PDF evaluation corpus also includes multi-page synthetic policy documents with recurring banners, document IDs, replacement-glyph artifacts, standalone list markers, and printed labels using `Page`, `Sheet`, and slash-separated formats. These files are preprocessing fixtures and must not cause company-specific cleaning rules.

Data generation must be seeded and deterministic so expected results can be reproduced.

## 13. Delivery phases

### Phase 1 — Foundation

- Package structure, typed configuration, metadata database, Pinecone vector-store interface, no-operation cache interface with Redis configuration placeholders, and synthetic data generator.
- FastAPI skeleton and health endpoints.

### Phase 2 — Ingestion and freshness

- Generalized LangChain PDF/DOCX loader adapters, selective OCR engine, deterministic normalizer, repeated-noise/page-label detector, entropy quality gate, bounded OpenAI cleanup, configurable LangChain text splitter, Pinecone indexing adapter, spreadsheet loader, SQL watermark poller, watched-folder events, and metadata-controlled version activation.
- Clean/scan/mixed PDF fixtures plus noise-removal, protected-number, OCR fallback, entropy, change, deletion, idempotency, and latency tests.

### Phase 3 — Query workflows

- Typed LangGraph question-answer workflow, OpenAI structured router, OpenAI embeddings and bounded reranking, document retrieval, deterministic pandas pipeline, constrained SQL pipeline, hybrid synthesis, semantic grounding validation, and citations.

### Phase 4 — Evaluation and hardening

- Fifteen numeric fixtures, twenty router fixtures, change-then-ask harness, security checks, observability, and performance report.

## 14. Definition of done

The project is complete when:

- All supported source types are generated and ingested.
- Native, scanned, and mixed PDFs pass through the generalized preprocessing layer; only validated clean text is chunked and embedded.
- The API returns grounded, cited answers.
- Source edits and deletions are reflected within the update target.
- Old source versions cannot leak into post-update retrieval.
- All 15 numeric tests pass against independent pandas results.
- Router accuracy meets the stated threshold on all 20 labelled questions.
- Update-latency measurements meet the p95 target.
- Setup, configuration, architecture, limitations, and test commands are documented.

## 15. Open product decisions

These decisions do not block the initial implementation but should be confirmed before production hardening:

- Preferred model and embedding provider, including whether a fully local mode is required.
- Whether Streamlit is required in the first release or the FastAPI interface is sufficient.
- Whether PostgreSQL should replace SQLite for the final demonstration.
- Whether source conflicts should use configurable authority rankings by department.
- Exact hardware on which the five-second update-latency acceptance test will run.
- Redis adapter implementation timing, TTLs, capacity, invalidation strategy, and operational topology.
