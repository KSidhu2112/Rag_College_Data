# AI_RAG Project Audit

Audit date: 2026-11-12

## Existing features

- FastAPI already exposes general chat, placement chat, PDF processing, placement statistics, company/year queries, package queries, history, and database status.
- The placement retrieval module combines MongoDB aggregation queries with Atlas Vector Search over `placement_documents`.
- The PDF processor extracts tables and page text, stores structured rows in `placement_records`, stores 384-dimensional MiniLM vectors in `placement_documents`, and uses source/page metadata.
- The React application already has a dashboard, company search/detail views, a placement/general chat view, local session history, PDF processing status, suggested prompts, source display, and responsive styles.
- Placement PDFs for 2021–2026 are present in `College_Data/`. Other college PDFs are kept out of bulk placement ingestion.
- The intended existing database and collection names in code are `learnhub_db`, `placement_records`, `placement_documents`, and `chat_history`.

## Findings and gaps

### Provider and dependencies

- `backend/main.py` defaulted to Groq and contained xAI, OpenAI, Anthropic, and Google Gemini code paths. This conflicts with the Ollama-only requirement.
- `backend/requirements.txt`, `scripts/ingest.py`, and old diagnostic scripts still referenced paid/cloud model SDKs. The old ingestion script could also select a cloud embedding provider.
- Model construction happened during module import, while generation failures were returned as generic 500 errors. Ollama unavailable, missing model, timeout, and generation failures were not distinguished.
- `backend/.env.example` contained provider API key placeholders and lacked Ollama settings.

### MongoDB and retrieval

- Database and collection names were hard-coded in multiple modules, making safe configuration and consistent verification difficult.
- `main.py`, `pdf_processor.py`, and `placement_rag.py` had separate Mongo client configuration paths. `placement_rag.get_mongo_client` was imported into `main.py` but unused.
- Database status reported counts but did not inspect Atlas Search index readiness or validate the `embedding` field dimensions and cosine similarity definition.
- Atlas Vector Search errors were swallowed into an empty result, so the chat could not distinguish unavailable index/search from no matching documents.
- Numerical intent handling missed generic year comparisons and company-wise/year-specific listing questions. Company/year filters were not consistently passed into structured aggregation queries, and lowest-package queries were absent.
- Existing query pipelines were generally based on `placement_records`, which is the correct source for exact counts; semantic retrieval should remain context support rather than the source of totals.

### PDF extraction and ingestion

- `pdf_processor.py` already extracts table rows and page text with `pdfplumber`; each record and chunk retains PDF filename, page, year, and academic year.
- Header selection used broad substring checks, so headings such as serial-number columns could be mistaken for student counts. Multi-page tables were parsed page-by-page, relying on each page to repeat its header.
- PDF parse exceptions could be logged and reduced to empty extraction results without a clear per-file failure.
- Duplicate ingestion checks exist for structured rows and chunks. Existing collections are not dropped or recreated. The processor creates ordinary deduplication indexes, not a Vector Search index.
- PDFs exist in both `College_Data/` and `data/`; bulk processing is intentionally scoped to `College_Data/` to avoid ingesting library/hostel/course documents.

### Frontend and API

- The frontend uses the existing FastAPI placement endpoints through the Vite `/api` proxy and already supplies chat loading/error states, suggestions, year filters, source labels, dashboard statistics, and job polling.
- Chat sessions are stored in browser local storage, while messages are also written to MongoDB by the API. The `/sessions` and `/history` APIs exist but are not used to initialize the UI.
- The UI surfaces raw backend error details. The backend also returned exception text and logged tracebacks from chat failures, which risks exposing configuration details.
- Existing route names use `/placement/...` plus `/chat`; the Vite proxy removes `/api`, so these are already compatible without duplicate endpoint implementations.

## Runtime checks not yet established by source inspection

- Atlas network connectivity, actual database contents, and the live Vector Search index state require a runtime connection. No secrets are included in this audit.
- Ollama availability and whether `llama3.2` is installed require checking the local Ollama service.
- PDF extraction quality and the React build require executing the project checks after implementation.

## Worktree note

The Git worktree already contained numerous modified, deleted, and untracked files before implementation, including core application files and PDFs. A commit checkpoint would capture unrelated pre-existing edits, so no checkpoint commit was created. Existing files and user data are being preserved in place.

## Implementation and verification update

- Replaced all runtime chat-provider branches with `ChatOllama` (`llama3.2`, temperature 0.2, local base URL). Legacy model-check scripts now check Ollama or local MiniLM only; cloud LLM SDK dependencies were removed after those references were converted.
- Fixed MongoDB chat-history construction to reuse the existing verified Atlas client. Previously unsupported TLS keyword arguments caused history storage to fall back to in-memory history.
- Added Atlas index inspection for state, queryability, vector dimensions, cosine similarity, and `year`/`company` filters. No Atlas index is automatically created or replaced.
- Expanded structured retrieval for company/year totals and comparisons, company-wise statistics, highest/lowest packages, recruiter rankings, package thresholds, and all-six-year company presence. Exact counts come from MongoDB aggregations; missing source counts are called out as subtotals.
- Improved table-header detection, continuation-page handling, salary/stipend parsing, record classification, page-aware chunk deduplication, and 384-dimension validation. Local extraction found all six reports. The 2026 extracted selection sum was 1,305, matching that report's printed total.
- Updated the React chat initialization and lint issues while preserving the existing dashboard, search, chat, and processing UI. Updated README setup and Atlas index instructions.
- Redacted literal credentials from the current project reports and made the MongoDB diagnostic scripts read-only and credential-safe. One redacted report is tracked by Git; its earlier committed version may still contain the exposed credentials, so those credentials should be rotated and repository history cleaned separately.

### Checks executed

- `python -m unittest test_placement_logic.py`: 11 tests passed.
- Python compilation for the backend modules: passed.
- `npm run lint`: passed.
- `npm run build`: passed; Vite reports a non-fatal JavaScript bundle size warning (539 kB before gzip).
- Ollama `llama3.2` connection and a short generation: passed.
- Exact PDF processor MiniLM embedding generation: passed with 384 finite dimensions.
- FastAPI `GET /`: 200. FastAPI `GET /health`: 503 because Atlas could not be reached; the same response confirmed Ollama is available and `llama3.2` is installed.
- Local MongoDB Atlas verification was attempted from the sandbox and with network escalation; both attempts ended in `ServerSelectionTimeoutError`. As a result, live collection counts, Atlas Vector Search readiness, Mongo-backed query results, PDF ingestion into Atlas, and full React-to-API proxy behavior remain unverified. No database data or indexes were changed.
