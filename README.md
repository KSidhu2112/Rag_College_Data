# CVR Placement Intelligence

An existing FastAPI and React application for searching and analysing CVR College placement reports from 2021–2026. Exact counts, comparisons, company statistics, and package extrema use MongoDB aggregation over `placement_records`. Atlas Vector Search retrieves supporting PDF context. Ollama `llama3.2` writes natural-language answers locally.

## Architecture

- `backend/main.py`: FastAPI routes, Ollama calls, chat history, and the retained FAISS path for general college documents.
- `backend/placement_rag.py`: structured MongoDB analytics and Atlas Vector Search retrieval for placement records.
- `backend/pdf_processor.py`: existing `pdfplumber` extraction, MiniLM embedding generation, page/source metadata, and idempotent ingestion.
- `frontend/`: Vite/React dashboard, company search, chat, and PDF processing interface.
- `College_Data/`: placement PDFs used by the bulk processor. Other college PDFs are ignored by bulk placement ingestion.

The production placement retrieval path is MongoDB Atlas. The FAISS index remains only for the separate general-college chat route (`POST /chat`); it is not used for placement totals or placement semantic retrieval.

## Configuration

Copy `backend/.env.example` to `backend/.env` only if you do not already have a local environment file. Keep the existing `MONGO_URI` and any other private values. The backend environment needs:

```dotenv
PROVIDER=ollama
MODEL_NAME=llama3.2
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_TIMEOUT_SECONDS=120
DB_NAME=learnhub_db
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2
```

The current collection names are `placement_records`, `placement_documents`, and `chat_history`. They can be changed with `PLACEMENT_RECORDS_COLLECTION`, `PLACEMENT_DOCUMENTS_COLLECTION`, and `CHAT_HISTORY_COLLECTION`; the current database name can be set with `DB_NAME`. No cloud LLM provider is configured or used.

## MongoDB Atlas Vector Search

The backend reads the existing index named `placement_vector_index`; it never creates, drops, or replaces an Atlas Search index. The index must use this definition on `learnhub_db.placement_documents`:

```json
{
  "fields": [
    { "type": "vector", "path": "embedding", "numDimensions": 384, "similarity": "cosine" },
    { "type": "filter", "path": "year" },
    { "type": "filter", "path": "company" }
  ]
}
```

In Atlas, open **Database → Browse Collections → learnhub_db → placement_documents → Search Indexes**. Inspect the existing `placement_vector_index` and confirm it is `READY` and queryable. If it is missing, create it there with the JSON above and the exact name `placement_vector_index`; do not create a second index with another name. `GET /health` and `GET /placement/db-status` report the actual state.

## Setup and start

Use the existing Python environment if you have one. From a fresh checkout, create one under `backend/` and install the backend dependencies:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Install and start Ollama, then download the required local model once:

```powershell
ollama serve
ollama pull llama3.2
```

In another terminal, start the API:

```powershell
cd backend
python -m uvicorn main:app --reload --host 0.0.0.0 --port 8001
```

In another terminal, start the React app:

```powershell
cd frontend
npm install
npm run dev
```

Open the Vite URL printed in the terminal (configured for port 3000). The Vite `/api` proxy forwards to `http://localhost:8001`.

## Process the placement reports

Start the backend, open **Process PDFs**, then choose **Process All Placement PDFs**. The processor reads placement PDFs from `College_Data/`, skips non-placement documents, preserves each source filename and page number, and skips already ingested rows/chunks. It does not delete existing collections or create an Atlas Vector Search index. Use `GET /placement/process/status/{job_id}` to inspect the result.

Rows without a student count remain unknown. Aggregated totals report a subtotal and the number of rows with missing counts rather than treating missing values as zero. Internship records are kept separate from full-time placement totals.

## API routes

- `GET /health`: Ollama model, MongoDB connection, embedding settings, and Atlas index readiness.
- `POST /placement/chat`: placement-focused hybrid RAG chat.
- `POST /chat` and `POST /ask`: retained general-college FAISS chat.
- `GET /placement/stats`: dashboard totals, available years, and package summary.
- `GET /placement/company/{company_name}`: company history and source records.
- `GET /placement/year/{year}`: full-time placement rows, top recruiters, and highest package.
- `GET /placement/highest-packages`: yearly highest package, optionally filtered by `year`.
- `GET /placement/companies-every-year`: companies found in every available report year.
- `GET /placement/companies?q=&year=&limit=`: company search and year filtering.
- `POST /placement/compare`: company comparison (`{"companies":["Amazon","Google"],"years":[2021,2026]}`).
- `POST /placement/packages-above`: package filter (`{"min_lpa":10,"year":2025}`).
- `POST /placement/process`: start bulk PDF ingestion.
- `GET /placement/db-status`: existing collection counts, available years, and index readiness.

## Verification

Offline placement logic tests:

```powershell
cd backend
python -m unittest test_placement_logic.py
```

Frontend checks:

```powershell
cd frontend
npm run lint
npm run build
```

Live Ollama and Atlas checks require the local Ollama service/model and configured Atlas network access. Do not treat an unavailable index as ready: create or repair the existing Atlas index manually, then check `/health` again.
