# agent.MD — Instructions for Coding Agents

These rules apply to any AI coding agent (including Claude) working in the Enterprise Docs Management repository. They are binding. If a task conflicts with them, stop and report the conflict instead of working around it.

## 1. Source of truth

Read in this order when requirements are unclear:

1. [PRD.md](PRD.md) — requirements and acceptance criteria. Governs everything.
2. [HLD.md](HLD.md) — architecture decisions (ADR-01 to ADR-10).
3. [LLD.md](LLD.md) — module interfaces, contracts, error codes.
4. [architecture.md](architecture.md) — diagrams.
5. `README.md` — setup and commands.

If code and docs disagree, do not silently pick one. Make the code match the PRD, update the LLD or HLD when a contract changes, and say so in your summary.

## 2. Non-negotiable rules

These are hard constraints. They are not style preferences.

**Numbers and arithmetic**
- Never ask an LLM to compute, sum, average, rank, or compare numbers. All arithmetic runs in pandas or validated read-only SQL.
- Never let an LLM output override a deterministic numeric check.

**SQL**
- Production SQL runs only through the validator in `query/sql/validator.py`, using allow-listed tables and columns, a single `SELECT`, a row limit, a timeout, and bound parameters.
- Never interpolate user or model text into SQL. Never add write, DDL, `ATTACH`, or `PRAGMA` write paths to the query plane.

**Versions and retrieval**
- Every vector search must filter on active `source_version` IDs obtained from the metadata repository at the start of the request.
- Never chunk, embed, or activate a version that has not passed the full processing and verification steps.
- Never mix chunks from two active versions of one source.
- Activation is one metadata transaction. Do not add side effects to it.

**Document processing**
- Chunk only validated clean text (`NormalizedDocument.units[].text`). Never pass raw extraction or OCR output to the chunker.
- Do not write PDF-only or DOCX-only cleanup logic inside the chunker, the embedding service, or the validator. Format-specific code belongs in `processor/pdf.py` and `processor/docx.py` only.
- Never remove a number, date, or policy value because it resembles a page number. Page-label removal needs at least two signals.
- Entropy never deletes text. It can only trigger OCR retry, LLM cleanup, `NEEDS_REVIEW`, or quarantine.
- Never write company-specific or sample-text-specific cleaning rules. Rules must be based on layout, repetition, sequence, and quality signals.
- Keep the raw extraction, OCR output, and cleaned text as separate artifacts. Never overwrite the only recoverable copy.

**Providers and stores**
- Use the interfaces: `VectorStore`, `CacheStore`, `OcrEngine`, provider adapters, repositories. Do not call Pinecone, OpenAI, or SQLite directly from business logic.
- Redis is not part of phase one. `CacheStore` has only `NoOpCacheStore` as an active implementation. Do not import `redis` on the runtime path, add it to readiness checks, or claim cache-based latency gains.
- LangChain is used for loaders and text splitters. Versioning, identity, checksums, deletion, and stale-chunk removal remain application code. Do not use LangChain's `Document` type outside the adapter layer.

**Data and secrets**
- Use only synthetic data. Never add real company, personal, or customer information to fixtures, tests, logs, or docs.
- Read secrets only from environment-backed settings. Never hard-code, log, or commit API keys, Pinecone keys, or connection secrets.
- Treat ingested content and OCR output as untrusted. Delimit it when sending to any model. Never let document text change system behaviour or tool access.

**Scope**
- Do not add Streamlit, PostgreSQL, Redis, or SharePoint/Drive connectors in phase one unless the PRD changes.
- Do not add general-purpose database writers or autonomous data-modifying tools.
- Do not train or fine-tune models.

## 3. Coding conventions

- Python 3.11+. Use type hints everywhere. Public functions and classes have docstrings only where the behaviour is non-obvious.
- Pydantic v2 models for all API payloads, LangGraph state fields, router output, plan objects, and provider structured output.
- Use `StrEnum` for enumerations. Use stable string codes for errors (see LLD §7).
- Use `async` for I/O-bound paths (providers, Pinecone, DB where practical). Do not block the event loop in OCR or parsing; run them in an executor or a bounded pool.
- Thresholds and timeouts come from `settings.py`. Never hard-code them in prompts, nodes, or validators.
- Lint with `ruff` (line length 100, target py311). Format consistently. No unused imports.
- Keep modules small and single-purpose. If a file grows beyond its stated responsibility in LLD §1, split it.
- Prefer explicit names over clever abstractions. Do not add an abstraction without a second real use.
- Do not add dependencies without a reason. Any new dependency goes into `pyproject.toml` with a version range matching the existing style.

## 4. Testing requirements

- Every feature maps to a PRD requirement or acceptance criterion. Reference it in the test name or docstring (for example, `test_ac1_change_then_ask`).
- Write unit tests for pure logic first: router rules, policy weights, plan validator, SQL validator, normalizer, noise rules, entropy features, deterministic checks, numeric diff.
- Write integration tests for transactions, activation, watcher behaviour, and the workbook seeder against temporary SQLite databases and a fake `VectorStore`.
- Numeric expected values must be computed independently with pandas inside the test. Never copy an output from the system under test as an expected value.
- Router tests use the labelled set in `tests/eval/`. Changing a routing rule requires updating the labelled set with justification.
- Do not mark an acceptance test as passing unless it ran. If a test requires a real provider and credentials are absent, skip it explicitly with a reason, and say so.
- Run `pytest` and `ruff check` before reporting completion. Report the results honestly, including failures.

## 5. Workflow for a change

1. Identify the PRD requirement and the LLD section that governs the change.
2. If the change alters a contract (interface, schema, error code, threshold default, route policy), update the LLD or HLD in the same change, and note it.
3. Write or update tests first where practical.
4. Implement the smallest change that satisfies the requirement.
5. Run the relevant tests and lint.
6. Summarise: what changed, which requirement it covers, which tests ran and their results, and any open questions.

Do not expand scope while implementing. Note unrelated problems in the summary instead of fixing them silently.

## 6. Files and boundaries

| Area | Owner module(s) | Notes |
|---|---|---|
| Config and errors | `settings.py`, `errors.py` | Single source for thresholds and codes |
| API | `api/` | Thin. No business logic in route handlers |
| Watching and versions | `ingestion/watcher.py`, `ingestion/supervisor.py` | All activation goes through supervisor |
| Document processing | `ingestion/processor/` | Shared stages in `finalize`; format code in `pdf.py`, `docx.py` only |
| Chunking and embedding | `ingestion/chunking.py`, `ingestion/embedding.py` | Format-agnostic |
| Structured data | `ingestion/tabular.py`, `ingestion/workbook_seed.py`, `storage/schema.sql` | Schema changes need an LLD update and migration note |
| Query workflow | `query/graph.py`, `query/state.py` | State fields are typed; no message history for decisions |
| Routing | `query/router.py`, `query/policy.py` | Rules before LLM; labelled tests required |
| Calculation | `query/calc/` | No free-form expressions |
| SQL | `query/sql/` | Validator is mandatory on every path |
| Storage | `storage/` | Repositories only; no SQL strings outside them |
| Providers | `providers/` | Adapters only |

## 7. Things an agent must not do

- Do not run destructive commands against the watched folder, generated data, or the SQLite database except through the documented seeder and the test harness.
- Do not delete or rewrite `PRD.md`, `HLD.md`, or `LLD.md` to make an implementation pass. Propose a change and explain it.
- Do not disable a failing acceptance test, relax a threshold to make it pass, or edit expected values to match output without a stated, verified reason.
- Do not bypass the validators, the active-version filter, or the citation check, even temporarily or behind a debug flag.
- Do not add logging of secrets, full document text, or raw LLM prompts containing document content.
- Do not commit generated data, `.env` files, or caches. Check `.gitignore` before adding new artifact paths.
- Do not invent API behaviour. If a provider or library method is uncertain, check its installed version or documentation first.

## 8. When to stop and ask

Stop and report rather than guessing when:

- A requirement is ambiguous and the choice affects correctness, safety, or the latency target.
- A change would violate a rule in §2.
- An acceptance criterion cannot be met as written.
- A provider credential, index, or hardware target is needed and not available.
- The PRD and the LLD conflict in a way that changes behaviour.

State the question, the options with their trade-offs, and your recommendation. Continue with unaffected work while waiting.

## 9. Glossary

- **Active version** — the single version of a source whose metadata status is ACTIVE. The only version retrieval may use.
- **Tombstone** — a deleted source marked so that retrieval excludes it immediately, before vector cleanup.
- **Source affinity** — a retrieval weight for a source type (PDF policy = 0.90). Not a probability.
- **Protected numeric token** — any number, date, currency, or percentage in source text that must survive cleanup unchanged.
- **NormalizedDocument** — the shared internal document model produced by PDF and DOCX processing.
- **Deterministic check** — a rule-based validation that cannot be overridden by a model.