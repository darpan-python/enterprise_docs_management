# Enterprise Docs Management — Low-Level Design (LLD)

**Status:** Draft v1.0
**Requirements:** [PRD.md](PRD.md) · **Structure:** [HLD.md](HLD.md) · **Diagrams:** [architecture.md](architecture.md) · **Agent rules:** [agent.MD](agent.MD)

This document specifies module boundaries, interfaces, data contracts, state, validation rules, and error codes needed to implement the HLD. Where this document and the PRD disagree, the PRD governs and this document must be corrected.

---

## 1. Package layout

```text
src/enterprise_docs/
├── settings.py                  # pydantic-settings, typed config (all thresholds live here)
├── errors.py                    # stable error codes and typed exceptions
├── api/
│   ├── app.py                   # FastAPI factory, lifespan (repos, clients)
│   ├── routes_questions.py      # POST /v1/questions
│   ├── routes_sources.py        # GET /v1/sources, POST /v1/sources/reindex
│   ├── routes_ingestion.py      # GET /v1/ingestion/events
│   ├── routes_health.py         # /health/live, /health/ready
│   └── schemas.py               # request/response Pydantic models
├── ingestion/
│   ├── watcher.py               # watchdog observer, debounce, stability
│   ├── classifier.py            # path → source_id, source_type; hashing
│   ├── supervisor.py            # per-source lock, staging, activation, tombstones
│   ├── processor/
│   │   ├── base.py              # DocumentProcessor protocol
│   │   ├── pdf.py               # LangChain PDF loaders + page inventory
│   │   ├── docx.py              # Docx2txtLoader + heading/table adapter
│   │   ├── quality.py           # quality gate, entropy features
│   │   ├── ocr.py               # OcrEngine protocol + Tesseract adapter
│   │   ├── normalize.py         # Unicode, whitespace, dehyphenation
│   │   ├── noise.py             # repeated artifacts, page labels, audit spans
│   │   ├── cleanup_llm.py       # bounded structured-output cleanup
│   │   ├── validate.py          # post-clean validation, protected numerics
│   │   └── report.py            # processing report model
│   ├── chunking.py              # LangChain RecursiveCharacterTextSplitter wrapper
│   ├── embedding.py             # checksum-keyed embedding cache
│   ├── tabular.py               # XLSX/CSV → typed DataFrames
│   ├── workbook_seed.py         # attendance/leave workbook loader (transactional)
│   └── sql_poller.py            # watermark poller
├── query/
│   ├── graph.py                 # LangGraph StateGraph definition
│   ├── state.py                 # typed QAState
│   ├── router.py                # deterministic rules + OpenAI structured router
│   ├── policy.py                # topic-to-source policy, affinity weights
│   ├── retrieval.py             # vector + lexical retrieval, filters, thresholds
│   ├── rerank.py                # bounded OpenAI reranker
│   ├── calc/
│   │   ├── plan.py              # CalculationPlan model + validator
│   │   └── executor.py          # pandas execution
│   ├── sql/
│   │   ├── validator.py         # parse, allow-list, read-only enforcement
│   │   ├── templates.py         # parameterized templates for common questions
│   │   └── executor.py          # timeout, row limit, read-only connection
│   ├── compose.py               # grounded answer composition
│   └── validate.py              # deterministic and semantic validation gate
├── storage/
│   ├── schema.sql               # attendance/leave DDL (authoritative)
│   ├── metadata_repo.py         # sources, versions, events, traces
│   ├── business_repo.py         # employees, attendance, leave_requests, customers
│   ├── load_attendance_excel.py # CLI: python -m enterprise_docs.storage.load_attendance_excel
│   └── vector/
│       ├── base.py              # VectorStore protocol
│       └── pinecone_store.py    # LangChain Pinecone integration adapter
├── providers/
│   ├── openai_llm.py            # chat + structured output adapter
│   ├── openai_embed.py          # embeddings adapter
│   └── cache.py                 # CacheStore protocol, NoOpCacheStore
└── synthetic/
    ├── generate.py              # seeded generator entry point
    └── fixtures/                # PDF/DOCX/XLSX/CSV fixture builders
tests/
├── unit/                        # pure logic: router, validators, normalizer, plans
├── integration/                 # SQLite, Pinecone stub, watcher, processor
├── e2e/                         # API + change-then-ask
└── eval/                        # numeric and router labelled suites
```

## 2. Configuration

All thresholds and provider settings live in `settings.py`. Prompts never contain thresholds.

| Key | Default | Purpose |
|---|---|---|
| `WATCH_ROOTS` | `data/watched` | Allowed roots for ingestion |
| `DEBOUNCE_SECONDS` | `0.8` | Stability window before ingestion |
| `METADATA_DB_PATH` | `data/generated/enterprise_docs.sqlite3` | Metadata and business DB (SQLite) |
| `CHUNK_SIZE` | `1000` | Characters per chunk |
| `CHUNK_OVERLAP` | `150` | Overlap between chunks |
| `OCR_LANGUAGES` | `eng` | Tesseract language set |
| `OCR_DPI` | `300` | Render DPI |
| `OCR_TIMEOUT_SECONDS` | `20` | Per page |
| `OCR_MIN_CONFIDENCE` | `60` | Mean word confidence threshold |
| `OCR_CONCURRENCY` | `2` | Bounded OCR workers |
| `QUALITY_MIN_TEXT_CHARS` | `40` | Native page minimum |
| `QUALITY_MIN_PRINTABLE_RATIO` | `0.98` | Quality gate |
| `QUALITY_MAX_REPLACEMENT_RATIO` | `0.001` | Quality gate |
| `ENTROPY_LOW` / `ENTROPY_HIGH` | calibrated | Set from labelled fixtures (AC-6) |
| `CLEANUP_MODEL` | small configured model | Bounded cleanup |
| `CLEANUP_TIMEOUT_SECONDS` | `10` | Single retry allowed |
| `ROUTER_MODEL` | small configured model | Structured router |
| `ROUTER_TIMEOUT_SECONDS` | `3` | Fallback to rules on timeout |
| `EMBEDDING_MODEL` | configured | Stored with every vector |
| `EMBEDDING_DIMENSIONS` | must match index | Validated at startup |
| `RETRIEVAL_CANDIDATES` | `20` | Vector top-k before rerank |
| `RERANK_CANDIDATES` | `8` | Subset sent to reranker |
| `RELEVANCE_THRESHOLD` | calibrated | Below this → insufficient evidence |
| `PDF_SOURCE_AFFINITY` | `0.90` | Policy weight |
| `PINECONE_API_KEY` | env only | Secret |
| `PINECONE_INDEX` / `PINECONE_NAMESPACE` | — | Index and namespace |
| `PINECONE_CLOUD` / `PINECONE_REGION` | — | Serverless location |
| `SQL_ROW_LIMIT` | `1000` | Read-only query cap |
| `SQL_TIMEOUT_MS` | `2000` | Query timeout |
| `CACHE_BACKEND` | `none` | Only `none` is valid in phase one |
| `REDIS_URL` | optional | Ignored while backend is `none` |
| `CACHE_TTL_SECONDS` | `3600` | Reserved for future cache |

## 3. Core contracts

### 3.1 Source identity and version

```python
class SourceType(StrEnum):
    PDF = "pdf"; DOCX = "docx"; XLSX = "xlsx"; CSV = "csv"; SQL = "sql"

class SourceRecord(BaseModel):
    source_id: str               # sha1(logical_path) prefix; stable across edits
    logical_path: str            # relative to watch root
    source_type: SourceType
    status: Literal["ACTIVE", "QUARANTINED", "TOMBSTONED", "NEEDS_REVIEW"]
    active_version_id: str | None

class SourceVersion(BaseModel):
    version_id: str              # f"{source_id}:{content_hash[:16]}"
    source_id: str
    content_hash: str            # sha256 of file bytes (or row digest for SQL)
    size_bytes: int
    modified_at: datetime
    status: Literal["STAGED", "ACTIVE", "SUPERSEDED", "FAILED"]
    parser_id: str               # e.g. "langchain.PyPDFLoader@<ver>"
    splitter_id: str             # e.g. "RecursiveCharacterTextSplitter@<ver>"
    chunk_size: int
    chunk_overlap: int
    error_code: str | None
```

Invariant: at most one `ACTIVE` version per `source_id`, enforced by a partial unique index.

### 3.2 NormalizedDocument (shared contract for PDF and DOCX)

```python
class Unit(BaseModel):              # PDF page or DOCX logical section
    unit_id: str
    physical_index: int | None      # PDF page index (1-based); None for DOCX
    printed_label: str | None       # removed from text, kept for citation
    heading_path: list[str]         # DOCX headings; PDF sections when detectable
    extraction_method: Literal["native", "ocr", "hybrid"]
    text: str                       # cleaned, validated
    quality: QualityMetrics
    cleanup_actions: list[CleanupAction]
    warnings: list[str]

class NormalizedDocument(BaseModel):
    source_id: str
    version_id: str
    filename: str
    source_type: SourceType
    units: list[Unit]
    processing_report_id: str       # raw, OCR, cleaned artifacts are distinct
```

Only `units[].text` reaches the chunker. Raw extraction and OCR output are stored as separate artifacts keyed by `unit_id`.

### 3.3 Quality and cleanup records

```python
class QualityMetrics(BaseModel):
    char_count: int
    printable_ratio: float
    replacement_ratio: float
    alpha_ratio: float
    token_diversity: float
    avg_token_length: float
    repeated_char_ratio: float
    shannon_entropy: float
    ocr_confidence: float | None
    rules_triggered: list[str]
    disposition: Literal["CLEAN", "OCR_RETRY", "LLM_CLEANUP", "NEEDS_REVIEW", "QUARANTINE"]

class CleanupAction(BaseModel):
    action: Literal["remove_repeated_artifact", "remove_page_label", "remove_control_chars",
                    "remove_duplicate_line", "remove_orphan_marker", "llm_repair", "normalize"]
    page_or_unit: str
    reason: str
    confidence: float
    removed_text_sha256: str | None
    location: tuple[int, int] | None        # char offsets in unit text before cleanup
```

### 3.4 Chunk record (written to Pinecone metadata)

| Field | Type | Filter | Notes |
|---|---|---|---|
| `vector_id` | str | — | `f"{source_id}:{source_version}:{chunk_seq:05d}"` |
| `source_id` | str | yes | |
| `source_version` | str | yes | Version ID |
| `source_type` | str | yes | `pdf`, `docx` |
| `filename` | str | yes | |
| `logical_path` | str | — | |
| `physical_page` | int | — | PDF only |
| `printed_label` | str | — | PDF only, citation display |
| `heading_path` | str | — | DOCX; joined with ` > ` |
| `chunk_seq` | int | — | |
| `content_sha256` | str | — | Embedding cache key |
| `text` | str | — | Stored for citation display; Pinecone metadata size limits apply |
| `embedding_model` | str | yes | Rebuild when changed |
| `indexed_at` | str | — | ISO 8601 |
| `parser_id`, `splitter_id` | str | — | Reproducibility |
| `extraction_method` | str | — | `native`, `ocr`, `hybrid` |

Text longer than the metadata limit is stored in the metadata DB keyed by `content_sha256`, and the vector metadata carries only a reference.

### 3.5 Calculation plan

```python
class PlanFilter(BaseModel):
    column: str; op: Literal["==", "!=", "in", ">", ">=", "<", "<=", "between"]
    value: Any

class PlanOp(BaseModel):
    kind: Literal["sum", "count", "distinct_count", "mean", "median", "min", "max",
                  "difference", "ratio", "pct_change", "weighted_mean"]
    column: str | None
    weight_column: str | None = None
    numerator: str | None = None; denominator: str | None = None

class CalculationPlan(BaseModel):
    dataset: str                    # registry key: "<source_id>:<sheet_or_table>"
    source_version: str
    filters: list[PlanFilter] = []
    group_by: list[str] = []
    operation: PlanOp
    sort: Literal["asc", "desc"] | None = None
    limit: int | None = None
    units: str | None = None
    rounding: int = 2
```

Validator rules (deterministic, before execution):

- `dataset` must exist in the registry and be ACTIVE.
- Every referenced column must exist in that dataset's schema and match the operation's type (numeric for sum/mean/ratio).
- `kind` must be in the permitted set; there is no free-form expression.
- Ratio and pct_change with zero denominator fail with `CALC_DIVISION_BY_ZERO`.
- Empty filtered result fails with `CALC_EMPTY_RESULT` for aggregations other than count and sum.
- Incompatible units across operands fail with `CALC_UNIT_MISMATCH`.

Execution returns `CalculationResult { value, units, rounding, row_count, filters_applied, columns_used, plan_hash }`.

### 3.6 SQL execution contract

- The connection is opened in read-only mode (`file:...?mode=ro`) and uses a dedicated read-only role where the engine supports one.
- The validator parses the statement (sqlglot or equivalent), rejects anything that is not a single `SELECT`, rejects tables and columns outside the allow-list, rejects `ATTACH`, `PRAGMA` writes, and any DDL or DML, and requires a `LIMIT` not exceeding `SQL_ROW_LIMIT`.
- Parameters are bound, never interpolated.
- Templates in `templates.py` are preferred. The LLM may select a template and fill entities, but it does not author free SQL for production paths in phase one.
- Execution runs with `SQL_TIMEOUT_MS` via progress handler interruption.
- The result trace records the template ID, parameters, row count, and data watermark.

## 4. Ingestion detail

### 4.1 Watcher

- `watchdog` observer per watch root.
- Events are coalesced per path. A file is "stable" when size and mtime are unchanged for `DEBOUNCE_SECONDS` and the file opens for reading.
- Moves are handled as delete at old path plus create at new path, unless the content hash matches an existing source, in which case the logical path is updated without re-embedding.
- Duplicate events for the same content hash are no-ops (idempotency key: `(source_id, content_hash, event_type)`).

### 4.2 Supervisor state machine

```text
          stable file
IDLE ───────────────► HASHING ──same hash──► IDLE (event recorded)
                          │ new hash
                          ▼
                       PROCESSING ──error──► FAILED (prior ACTIVE kept)
                          │ ok
                          ▼
                       STAGING (chunk, embed, upsert, verify)
                          │ verify ok
                          ▼
                       ACTIVATING (txn: new ACTIVE, old SUPERSEDED)
                          │
                          ▼
                       CLEANUP_ASYNC (delete old vectors, idempotent)
                          │
                          ▼
                         IDLE
```

Rules:

- Each source has an `asyncio.Lock` keyed by `source_id`. A second update waits or coalesces to the newest hash.
- Staging writes are keyed by version ID. An interrupted staging run is discarded on restart and retried from the current stable file.
- Activation transaction: insert or update `source_versions` for the new version to `ACTIVE`, update the previous `ACTIVE` version to `SUPERSEDED`, update `sources.active_version_id`, and commit. Nothing else is in the transaction.
- Cleanup of superseded vectors runs after commit, in batches, and retries on failure. Superseded vectors remain unreachable because queries filter on active versions.
- Tombstone: on delete, set `sources.status = TOMBSTONED` and `active_version_id = NULL` first, then clean vectors. Retrieval excludes tombstoned sources immediately.

### 4.3 DocumentProcessor

```python
class DocumentProcessor(Protocol):
    source_type: SourceType
    def inventory(self, path: Path) -> StructuralInventory: ...
    def extract_native(self, path: Path, inv: StructuralInventory) -> RawExtraction: ...
    def finalize(self, raw: RawExtraction, ctx: ProcessContext) -> NormalizedDocument: ...
```

`PdfProcessor` and `DocxProcessor` implement extraction and inventory. `finalize` is shared and runs the common stages below.

Shared stage order inside `finalize`:

1. Quality gate on each unit (`quality.py`).
2. OCR for PDF units whose disposition is `OCR_RETRY` (`ocr.py`). DOCX units are not OCR'd.
3. Merge native and OCR by region. Prefer native where quality is high; prefer OCR only where native is missing or corrupt. Never concatenate duplicate copies.
4. Normalize (`normalize.py`): NFKC, ligature expansion, soft-hyphen removal, CRLF to LF, collapse horizontal whitespace, safe end-of-line dehyphenation only when the joined token is a dictionary-plausible word or appears elsewhere in the document.
5. Repeated artifact detection (`noise.py`): normalize lines by lowercasing, collapsing digits to `#`, and removing punctuation; group by fuzzy similarity (token Jaccard ≥ 0.9); require frequency ≥ 3 units or ≥ 50% of units and consistent vertical region. Matches are candidates; they become removals only when region and frequency are both satisfied.
6. Page-label removal: requires at least two signals (page-label regex AND margin region; or sequential series AND repeated placement). Body-text numbers are never removed on pattern alone.
7. Entropy and corruption: compute features; assign disposition. Entropy never deletes text.
8. LLM cleanup (`cleanup_llm.py`), only for units or spans with disposition `LLM_CLEANUP`, with local context and delimited untrusted input.
9. Post-clean validation (`validate.py`): protected-numeric diff, required-content presence, removed-span audit, quality re-check.
10. Hand the validated `NormalizedDocument` to the chunker.

### 4.4 Quality gate and OCR decision

```text
native_ok  = char_count >= QUALITY_MIN_TEXT_CHARS
           and printable_ratio >= QUALITY_MIN_PRINTABLE_RATIO
           and replacement_ratio <= QUALITY_MAX_REPLACEMENT_RATIO
           and alpha_ratio within configured band
if not native_ok                           → OCR_RETRY
if entropy in ambiguous band               → LLM_CLEANUP (only flagged spans)
if entropy high and printable/alpha poor   → NEEDS_REVIEW (corruption suspected)
if entropy very low and text is repeated   → review as watermark-only candidate
otherwise                                  → CLEAN
```

OCR retry policy: attempt 1 with `OCR_DPI`; on timeout or mean confidence below `OCR_MIN_CONFIDENCE`, attempt 2 with alternate profile (higher DPI, different page segmentation mode, deskew on). If still failing → `NEEDS_REVIEW`, and the page is excluded from chunking with a warning. It is never indexed as garbage.

### 4.5 LLM cleanup contract

Request (structured output):

```json
{
  "unit_id": "...",
  "spans": [{"span_id": "s1", "text": "...", "local_before": "...", "local_after": "..."}],
  "instructions_ref": "cleanup-v1"
}
```

Response schema:

```json
{
  "cleaned_text": "string",
  "removed_spans": [{"span_id": "s1", "reason": "string"}],
  "repairs": [{"span_id": "s1", "before_sha256": "...", "after_sha256": "..."}],
  "confidence": 0.0,
  "warnings": ["string"]
}
```

Acceptance checks (deterministic, all must pass, else reject and keep deterministic text):

- Schema validates.
- Every numeric token (integers, decimals, currency, percentages, dates) in the input span that is marked protected appears unchanged in output, in order.
- No new numeric token appears that is absent from the input.
- High-confidence source spans (non-ambiguous, from native text) are not removed.
- Output length within a bounded ratio of input length.
- Timeout or a second failure yields no LLM result. Retry is at most one.

The pre-LLM text and a unified diff are retained as artifacts.

### 4.6 Chunking

- `RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP, separators=["\n\n", "\n", ". ", " ", ""])`.
- Chunking is per unit so that page and heading metadata is never blended across units.
- Output chunk checksum is SHA-256 of normalized chunk text.
- Splitter identifier and config are recorded on the source version.

### 4.7 Embedding service

- Lookup by `content_sha256` and `embedding_model` in the metadata store. Hits reuse the stored vector.
- Misses are batched (size bounded by settings) and sent to OpenAI embeddings. Failures retry with exponential backoff and a bounded attempt count.
- Vectors are stored with the model identifier. A model change marks prior vectors incompatible; reindex is explicit, not automatic.

### 4.8 Pinecone adapter

Protocol:

```python
class VectorStore(Protocol):
    async def upsert(self, records: list[VectorRecord], namespace: str) -> None: ...
    async def count(self, filter: dict, namespace: str) -> int: ...
    async def query(self, vector: list[float], filter: dict, top_k: int, namespace: str) -> list[Hit]: ...
    async def delete_by_version(self, source_id: str, source_version: str, namespace: str) -> None: ...
    async def delete_by_source(self, source_id: str, namespace: str) -> None: ...
    async def ping(self) -> None: ...
```

- Verification after upsert: `count({"source_id": ..., "source_version": ...})` equals expected chunk count; retry with bounded backoff before failing.
- Queries always include `{"source_version": {"$in": active_versions}}`. Active versions come from the metadata repo at query start, in the same request.
- Deletes are by version and idempotent.

## 5. Query detail

### 5.1 LangGraph state

```python
class QAState(TypedDict, total=False):
    trace_id: str
    question: str                       # normalized
    route: Literal["DOCUMENT_RAG", "TABULAR_MATH", "SQL_QUERY", "HYBRID", "CLARIFY"]
    route_source: Literal["rules", "llm", "fallback"]
    route_confidence: float
    intent: str
    source_candidates: list[SourceCandidate]
    source_affinity: dict[str, float]
    active_versions: dict[str, str]     # source_id → version_id, snapshot at start
    sql_entities: dict[str, Any]
    doc_hits: list[Hit]
    calc_result: CalculationResult | None
    sql_result: SqlResult | None
    draft_answer: str | None
    citations: list[Citation]
    semantic_check: SemanticCheck | None
    deterministic_checks: list[CheckResult]
    outcome: Literal["ANSWER", "CLARIFY", "INSUFFICIENT_EVIDENCE", "ERROR"]
    error_code: str | None
    timings: dict[str, float]
```

Critical decisions are read from typed fields. Message history is not used.

### 5.2 Graph topology

```text
validate ──► route ──┬─► policy ──┬─► retrieve ──► rerank? ──┐
                     │            ├─► calculate ─────────────┤
                     │            └─► sql ───────────────────┤
                     ├─► clarify ──────────────────────────► END
                     └─► (hybrid: retrieve ∥ calculate/sql) ─┤
                                                             ▼
                                              compose ──► semantic_check
                                                             ▼
                                              deterministic_check ──► answer ──► END
                                                    └─► insufficient/unsafe ──► END
```

Independent branches run with `asyncio.gather`. Each node has a timeout. Provider retries are scoped to the provider call and never repeat completed calculations.

### 5.3 Route resolution

1. Normalize: lowercase, trim, collapse whitespace, map misspellings (`refferal`, `referal` → `referral`).
2. Deterministic rules, evaluated in priority order:
   - Attendance vocabulary (`present`, `absent`, `check-in`, `check out`, `worked hours`, `late`, `attendance rate`) → `SQL_QUERY`.
   - Leave-taken vocabulary (`how much leave have I taken`, `my leave`, `leave request`, `approval status`) with a first-person marker → `SQL_QUERY`.
   - Policy vocabulary with entitlement and first-person usage together → `HYBRID`.
   - Referral vocabulary → `DOCUMENT_RAG` with DOCX preference.
   - Numeric aggregation over an identified dataset → `TABULAR_MATH`.
3. If no rule matches with high precision, or several rules conflict, call the OpenAI router.
4. Router output (Pydantic):

```python
class RouterDecision(BaseModel):
    intent: str
    route: Literal["DOCUMENT_RAG", "TABULAR_MATH", "SQL_QUERY", "HYBRID", "CLARIFY"]
    source_types: list[Literal["pdf", "docx", "xlsx", "csv", "sql"]]
    source_affinity: dict[str, float]
    sql_entities: dict[str, str] = {}
    confidence: float
    reason: str
```

5. Confidence below `ROUTER_MIN_CONFIDENCE` → `CLARIFY`. Timeout or error → rules fallback; if no rule matches → `CLARIFY`.

For the ambiguous "leave" question, `CLARIFY` asks one focused question such as whether the user wants their leave balance or the leave policy, unless the question is compound enough to run hybrid safely.

### 5.4 Retrieval

1. Embed the question (cache not applicable in phase one; embedding of the question is a single provider call).
2. Query the vector store for `RETRIEVAL_CANDIDATES` with active-version filter and source-type filter from policy.
3. Apply source-affinity weighting: `score' = score × affinity(source_type)`; PDF affinity is `PDF_SOURCE_AFFINITY`.
4. Lexical boost for exact matches on filename, heading, or entity names.
5. If top score is below `RELEVANCE_THRESHOLD`, retry once with the DOCX-or-other-type fallback permitted by policy; if still below, `INSUFFICIENT_EVIDENCE`.
6. If the top-k is ambiguous (score gap below configured margin across differing sources), send `RERANK_CANDIDATES` to the reranker. The reranker returns structured `{chunk_id, score, reason}` and is bounded by timeout.

### 5.5 Composition and validation

Composition receives only execution evidence. It must produce claims, each with one or more citation IDs.

Deterministic checks (all required):

| Check | Failure code |
|---|---|
| Schema of draft | `VAL_SCHEMA` |
| Every citation ID exists in evidence | `VAL_CITATION_MISSING` |
| Every cited version is ACTIVE | `VAL_VERSION_INACTIVE` |
| Numeric values in answer match calculation or SQL result exactly after rounding | `VAL_NUMERIC_MISMATCH` |
| No retrieved chunk from a non-active version | `VAL_STALE_CHUNK` |
| SQL statements were validated and executed read-only | `VAL_SQL_UNSAFE` |
| Answer contains no factual claim without a citation (sentence-level heuristic plus claim list) | `VAL_UNCITED_CLAIM` |

Semantic check (OpenAI structured output): `supported`, `addresses_question`, `unsupported_claims[]`, `missing_citations[]`. A semantic failure downgrades to `INSUFFICIENT_EVIDENCE` or triggers a single regeneration. It never overrides a deterministic failure.

Response (`POST /v1/questions`):

```json
{
  "answer": "string",
  "route": "DOCUMENT_RAG",
  "citations": [{"id": "c1", "filename": "leave_policy.docx", "location": "Annual leave > Entitlement",
                 "source_version": "...", "kind": "docx"}],
  "source_versions": ["..."],
  "calculation": null,
  "freshness": "2026-11-28T16:47:00+05:30",
  "confidence": 0.0,
  "warnings": [],
  "trace_id": "..."
}
```

Clarification and insufficient-evidence outcomes return the same envelope with `answer` replaced by a typed `clarification_question` or `insufficient_evidence` field, and `calculation` and `citations` empty.

## 6. Storage detail

### 6.1 Attendance and leave SQLite

The authoritative DDL is `src/enterprise_docs/storage/schema.sql`. Summary:

```sql
CREATE TABLE employees (
  employee_id TEXT PRIMARY KEY,
  employee_name TEXT NOT NULL,
  department TEXT NOT NULL,
  location TEXT,
  email TEXT UNIQUE,
  join_date TEXT NOT NULL,            -- ISO YYYY-MM-DD
  manager_name TEXT,
  is_active INTEGER NOT NULL CHECK (is_active IN (0,1)),
  annual_leave_entitlement_days INTEGER NOT NULL CHECK (annual_leave_entitlement_days >= 0)
);

CREATE TABLE leave_requests (
  leave_request_id TEXT PRIMARY KEY,
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  leave_type TEXT NOT NULL,
  start_date TEXT NOT NULL,
  end_date TEXT NOT NULL CHECK (end_date >= start_date),
  leave_days REAL NOT NULL CHECK (leave_days >= 0),
  leave_hours REAL NOT NULL CHECK (leave_hours >= 0),
  approval_status TEXT NOT NULL CHECK (approval_status IN ('Approved','Pending','Rejected','Cancelled')),
  requested_on TEXT NOT NULL,
  reason TEXT
);

CREATE TABLE attendance (
  attendance_id TEXT PRIMARY KEY,
  employee_id TEXT NOT NULL REFERENCES employees(employee_id),
  work_date TEXT NOT NULL,
  day_name TEXT NOT NULL,
  attendance_status TEXT NOT NULL,
  check_in_time TEXT,
  check_out_time TEXT,
  scheduled_hours REAL NOT NULL CHECK (scheduled_hours >= 0),
  worked_hours REAL NOT NULL CHECK (worked_hours >= 0),
  leave_hours REAL NOT NULL CHECK (leave_hours >= 0),
  leave_type TEXT,
  leave_request_id TEXT REFERENCES leave_requests(leave_request_id),
  approval_status TEXT,
  notes TEXT,
  UNIQUE (employee_id, work_date)
);

CREATE INDEX ix_att_emp_date ON attendance(employee_id, work_date);
CREATE INDEX ix_att_status_date ON attendance(attendance_status, work_date);
CREATE INDEX ix_leave_emp_start ON leave_requests(employee_id, start_date);
CREATE INDEX ix_leave_type_status ON leave_requests(leave_type, approval_status);
```

Status and leave-type values are enumerated in the schema file; the seeder rejects any value outside the enumerations.

### 6.2 Workbook seeder

1. Open the workbook read-only with `openpyxl`.
2. Verify exact sheet names and header rows. Any difference aborts before writing.
3. Convert Excel dates to ISO strings; booleans (`TRUE`/`FALSE`, `Yes`/`No`) to `1`/`0`.
4. Within one transaction: delete in reverse dependency order (`attendance`, `leave_requests`, `employees`), insert in dependency order.
5. Run `PRAGMA foreign_key_check`; if it returns rows, roll back.
6. Commit. Log counts: expected 2 employees, 40 attendance rows, 6 leave requests for the synthetic workbook.

### 6.3 Metadata repository

Tables: `sources`, `source_versions`, `ingestion_events`, `answer_traces` as defined in PRD §10. Additional constraints:

- Partial unique index: `UNIQUE(source_id) WHERE status = 'ACTIVE'` on `source_versions`.
- `answer_traces.source_version_ids` stored as JSON text; `calculation_plan_hash` is SHA-256 of canonical plan JSON.
- All write methods are idempotent via natural keys.

## 7. API detail

| Method | Path | Request | Response | Errors |
|---|---|---|---|---|
| POST | `/v1/questions` | `{question, options?}` | Answer envelope (§5.5) | `QUESTION_INVALID`, `DEPENDENCY_UNAVAILABLE`, `ROUTE_CLARIFY` |
| GET | `/v1/sources` | — | `[SourceRecord + active version summary]` | — |
| POST | `/v1/sources/reindex` | `{source_id, force?}` | `202 {job_id}` | `SOURCE_NOT_FOUND`, `PATH_NOT_ALLOWED`, `REINDEX_IN_PROGRESS` |
| GET | `/v1/ingestion/events` | `?limit&source_id` | `[IngestionEvent]` with stage timings | — |
| GET | `/health/live` | — | `200 {status: "ok"}` | — |
| GET | `/health/ready` | — | `200` or `503` with per-dependency status | — |

Error envelope:

```json
{"error": {"code": "DEPENDENCY_UNAVAILABLE", "message": "...", "trace_id": "...", "retryable": true}}
```

Stable error code catalogue (partial):

| Code | Meaning |
|---|---|
| `SOURCE_UNSUPPORTED` | Type not supported |
| `SOURCE_UNREADABLE` | Loader failed; source quarantined |
| `OCR_LOW_CONFIDENCE` | Page marked `NEEDS_REVIEW` |
| `CLEANUP_REJECTED` | LLM output failed deterministic checks |
| `INDEX_VERIFY_FAILED` | Pinecone count mismatch |
| `ACTIVATION_FAILED` | Metadata transaction failed |
| `SQL_UNSAFE` | Validator rejected statement |
| `SQL_TIMEOUT` | Execution exceeded limit |
| `CALC_INVALID_PLAN` | Plan validation failed |
| `CALC_DIVISION_BY_ZERO`, `CALC_EMPTY_RESULT`, `CALC_UNIT_MISMATCH` | Calculation edge cases |
| `VAL_*` | Validation failures (§5.5) |
| `DEPENDENCY_UNAVAILABLE` | Provider or store unreachable |

## 8. Observability detail

- Logging: `structlog` or stdlib JSON formatter. Fields: `trace_id`, `node`, `route`, `source_id`, `source_version`, `duration_ms`, `counts`, `provider`, `tokens`, `outcome`, `error_code`.
- Never log: API keys, full document text, full question text in ingestion logs. Question hash is logged instead.
- Timings: each stage writes to `timings` in state and to `ingestion_events.stage_timings_json` for ingestion.
- Metrics (optional in phase one): counts of routes, validation failures by code, p50/p95 latency per stage.

## 9. Testing design

| Level | What | Tooling |
|---|---|---|
| Unit | Router rules, policy, CalculationPlan validator, SQL validator, normalizer, noise rules, entropy features, deterministic checks | pytest |
| Integration | Metadata repo transactions, workbook seeder, watcher with temp dirs, processor on fixtures, Pinecone adapter against a stub | pytest + temp SQLite + fake VectorStore |
| Contract | VectorStore and OpenAI adapters against recorded responses | pytest with fixtures |
| E2E | Change-then-ask (AC-1), deletion (AC-5), malformed replacement (AC-5) | pytest + httpx; real providers gated by env flag |
| Evaluation | 15 numeric questions vs pandas reference (AC-2); 20 router questions (AC-3); PDF corpus (AC-6); latency runs (AC-4) | `tests/eval/` with labelled JSON |

Test data is generated by `synthetic/generate.py` with a fixed seed. Expected values are computed independently in pandas inside the test, not copied from the system under test.

Required fixture set (PRD §12): `employee_handbook.pdf`, `leave_policy.docx` (18→20 days), `expense_policy.docx`, `company_metrics.xlsx`, `regional_targets.csv`, customers SQL table, plus the PDF preprocessing corpus.

## 10. Requirement traceability (summary)

| PRD | LLD location |
|---|---|
| FR-1, FR-2 | §4.1, §9 fixtures |
| FR-3 | §4.1, §4.2 |
| FR-4 | §4.2, §3.1 invariant |
| FR-5, FR-5A | §3.2, §4.3, §4.6 |
| FR-5B | §4.4 OCR policy, §2 config |
| FR-5C | §4.3 stage 5–6 |
| FR-5D | §3.3, §4.4 |
| FR-5E | §4.5 |
| FR-6 | §3.5, §4.3 tabular |
| FR-7 | §3.6 |
| FR-7A | §6.1, §6.2 |
| FR-8, FR-8A | §5.3 |
| FR-9 | §3.5 |
| FR-10 | §5.5 |
| FR-10A | §5.4, §4.7 |
| FR-10B | §4.8 |
| FR-10C | §2 config, providers/cache.py |
| FR-11 | §5.5, §3.4 |
| FR-12 | §7 |
| FR-13, FR-14 | §8, §5.1–5.2 |
| AC-1 to AC-7 | §9 |