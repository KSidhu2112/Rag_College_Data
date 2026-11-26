import os
import re
import logging
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Optional, List
from uuid import uuid4

from fastapi import FastAPI, HTTPException, UploadFile, File, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from dotenv import load_dotenv

# LangChain imports
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_ollama import ChatOllama
from langchain_community.vectorstores import FAISS
from langchain_classic.chains import ConversationalRetrievalChain
from langchain_classic.memory import ConversationBufferMemory
from langchain_core.prompts import PromptTemplate
from langchain_mongodb import MongoDBChatMessageHistory
from langchain_community.chat_message_histories import ChatMessageHistory
from langchain_core.retrievers import BaseRetriever
from langchain_core.documents import Document

import certifi
from pymongo import MongoClient

# Placement-specific modules
from pdf_processor import process_pdf, process_all_pdfs, get_embedding_model, normalize_company_name
from placement_rag import (
    DOCUMENTS_COLLECTION as RAG_DOCUMENTS_COLLECTION,
    EMBEDDING_DIMENSIONS,
    RECORDS_COLLECTION as RAG_RECORDS_COLLECTION,
    DB_NAME as RAG_DB_NAME,
    hybrid_retrieve,
    query_company_yearly,
    query_top_recruiter_per_year,
    query_highest_package,
    query_companies_above_package,
    query_companies_every_year,
    query_highest_packages_all_years,
    vector_index_status,
    vector_search,
)

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Load environment variables
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

app = FastAPI(title="CVR College Placement Intelligence API", version="2.0")

# Enable CORS
# IMPORTANT: allow_origins must NOT be ["*"] when allow_credentials=True.
# Explicitly list the frontend origin so the CORS spec is satisfied.
DEFAULT_ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
]
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "").split(",")
    if origin.strip()
] or DEFAULT_ALLOWED_ORIGINS
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,   # Set True only if you need cookies/auth headers
    allow_methods=["*"],
    allow_headers=["*"],
)

# Configuration
PROVIDER = os.getenv("PROVIDER", "ollama").strip().lower()
MODEL_NAME = os.getenv("MODEL_NAME", "llama3.2").strip()
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
OLLAMA_TIMEOUT_SECONDS = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "120"))
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
FAISS_INDEX_PATH = os.path.join(BASE_DIR, "faiss_index")
MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = os.getenv("DB_NAME", RAG_DB_NAME)
COLLECTION_NAME = os.getenv("CHAT_HISTORY_COLLECTION", "chat_history")
RECORDS_COLLECTION = os.getenv("PLACEMENT_RECORDS_COLLECTION", RAG_RECORDS_COLLECTION)
DOCUMENTS_COLLECTION = os.getenv("PLACEMENT_DOCUMENTS_COLLECTION", RAG_DOCUMENTS_COLLECTION)

# Default PDF directory
DEFAULT_PDF_DIR = os.path.join(os.path.dirname(BASE_DIR), "College_Data")

# Processing status tracking
processing_status = {}

# ----------------------------------------------------------------
# Local Ollama and embedding setup
# ----------------------------------------------------------------
embeddings = None

def get_embeddings():
    """Load the general-chat embedder only when the general FAISS route is used."""
    global embeddings
    if embeddings is None:
        try:
            logger.info("Loading local general-chat embedding model: %s", EMBEDDING_MODEL)
            embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
        except Exception as exc:
            logger.error("Embedding initialization failed [%s]", type(exc).__name__)
            return None
    return embeddings

def get_llm():
    """Build the configured local Ollama chat model; never fall back to a cloud API."""
    try:
        if PROVIDER != "ollama":
            raise RuntimeError("PROVIDER must be set to ollama")
        return ChatOllama(
            model=MODEL_NAME or "llama3.2",
            base_url=OLLAMA_BASE_URL,
            temperature=0.2,
            client_kwargs={"timeout": OLLAMA_TIMEOUT_SECONDS},
        )
    except Exception as e:
        logger.error("Ollama client initialization failed [%s]", type(e).__name__)
        return None

llm = get_llm()

def invoke_llm(prompt: str):
    """Invoke Ollama and turn common local-service failures into safe API errors."""
    if not llm:
        raise HTTPException(status_code=503, detail="Ollama is not configured. Set PROVIDER=ollama.")
    try:
        return llm.invoke(prompt)
    except Exception as exc:
        error_text = str(exc).lower()
        error_type = type(exc).__name__.lower()
        if "not found" in error_text and ("model" in error_text or MODEL_NAME.lower() in error_text):
            detail = f"Ollama model '{MODEL_NAME}' is not installed. Run: ollama pull {MODEL_NAME}"
            status_code = 503
        elif "timeout" in error_type or "timed out" in error_text or "timeout" in error_text:
            detail = "Ollama did not respond before the request timed out."
            status_code = 504
        elif any(token in error_text for token in ("connection refused", "connecterror", "connection error", "failed to connect")) or "connection" in error_type:
            detail = f"Ollama is unavailable at {OLLAMA_BASE_URL}. Start the local Ollama service and retry."
            status_code = 503
        else:
            detail = "Ollama could not generate a response. Check the local Ollama service and model."
            status_code = 502
        logger.error("Ollama request failed [%s]", type(exc).__name__)
        raise HTTPException(status_code=status_code, detail=detail) from None

def check_ollama_status():
    """Check local Ollama tags without generating a completion or logging details."""
    try:
        request = urllib.request.Request(f"{OLLAMA_BASE_URL}/api/tags", method="GET")
        with urllib.request.urlopen(request, timeout=3) as response:
            payload = json.loads(response.read().decode("utf-8"))
        models = [item.get("name", "") for item in payload.get("models", [])]
        installed = any(name == MODEL_NAME or name.startswith(f"{MODEL_NAME}:") for name in models)
        return {"available": True, "model": MODEL_NAME, "model_installed": installed}
    except Exception as exc:
        logger.info("Ollama health check unavailable [%s]", type(exc).__name__)
        return {"available": False, "model": MODEL_NAME, "model_installed": False}

# ----------------------------------------------------------------
# FAISS (for general college queries - unchanged)
# ----------------------------------------------------------------
def load_vector_db():
    model_embeddings = get_embeddings()
    if not model_embeddings:
        return None
    if os.path.exists(FAISS_INDEX_PATH):
        try:
            return FAISS.load_local(FAISS_INDEX_PATH, model_embeddings, allow_dangerous_deserialization=True)
        except Exception as e:
            logger.error("FAISS index loading failed [%s]", type(e).__name__)
            return None
    return None

vector_db = None

# ----------------------------------------------------------------
# MongoDB (shared for chat_history + placement data)
# ----------------------------------------------------------------
_mongo_client = None

def get_global_mongo_client():
    global _mongo_client
    if _mongo_client:
        return _mongo_client
    if not MONGO_URI:
        logger.error("MONGO_URI is not set in .env — cannot connect to MongoDB.")
        return None
    try:
        # Use certifi CA bundle so Atlas TLS certificates are verified correctly.
        # Do NOT set tlsAllowInvalidCertificates=True — it triggers Atlas auth errors.
        opts = {
            "tls": True,
            "tlsCAFile": certifi.where(),
            "serverSelectionTimeoutMS": 10000,
            "connectTimeoutMS": 10000,
            "socketTimeoutMS": 30000,
            "retryWrites": True,
            "appName": "CVRPlacement",
        }
        _mongo_client = MongoClient(MONGO_URI, **opts)
        # Verify connectivity — raises if auth fails
        _mongo_client.admin.command("ping")
        logger.info("MongoDB Atlas connected successfully.")
        return _mongo_client
    except Exception as e:
        # Log the error class only (not full URI which may contain credentials)
        logger.error("MongoDB connection failed [%s]", type(e).__name__)
        _mongo_client = None
        return None

def get_chat_history_store(session_id: str = "default_user"):
    """Return a chat history store. Reuses the global MongoDB client to avoid duplicate connections."""
    client = get_global_mongo_client()
    if client:
        try:
            return MongoDBChatMessageHistory(
                connection_string=None,
                session_id=session_id,
                database_name=DB_NAME,
                collection_name=COLLECTION_NAME,
                client=client,
            )
        except Exception as e:
            logger.error("MongoDB chat history initialization failed [%s]", type(e).__name__)
    return ChatMessageHistory()

# ----------------------------------------------------------------
# Retriever (FAISS)
# ----------------------------------------------------------------
class ScoreThresholdRetriever(BaseRetriever):
    vectorstore: FAISS
    threshold: float = 1.5
    k: int = 5

    def _get_relevant_documents(self, query: str) -> List[Document]:
        docs_and_scores = self.vectorstore.similarity_search_with_score(query, k=self.k)
        relevant = [doc for doc, score in docs_and_scores if score < self.threshold]
        logger.info(f"FAISS: {len(docs_and_scores)} docs, {len(relevant)} passed threshold")
        return relevant

def get_retriever(v_db):
    if not v_db:
        return None
    return ScoreThresholdRetriever(vectorstore=v_db, threshold=1.5, k=5)

# ----------------------------------------------------------------
# Prompts
# ----------------------------------------------------------------
QA_PROMPT_TEMPLATE = """You are an intelligent AI assistant for CVR College of Engineering.

You help students find information about placements, academics, and campus life.

Rules:
1. If context contains relevant placement data, use ONLY that data
2. Never fabricate placement statistics
3. Format tables in markdown when displaying multi-year data
4. Always mention source PDF when citing placement data
5. If data is not in context, say "data not available in the records"

Chat History:
{chat_history}

Context:
{context}

Question:
{question}

Answer:"""

QA_PROMPT = PromptTemplate(template=QA_PROMPT_TEMPLATE, input_variables=["context", "chat_history", "question"])

PLACEMENT_PROMPT_TEMPLATE = """You are the CVR College Placement Intelligence Assistant.
Your job is to answer placement-related questions ACCURATELY using ONLY the provided data.

CRITICAL RULES:
1. NEVER invent placement numbers, company names, or salary figures
2. If data is missing for a year, mark it as "Data N/A" - do NOT use 0
3. Show tables for year-wise comparisons
4. Always cite the source PDF
5. Distinguish internships from full-time placements
6. Do NOT mix up calendar year vs academic year

Data from CVR Placement Records:
{structured_data}

Semantic Context from PDFs:
{semantic_context}

User Question: {question}

Instructions:
- Format cross-year tables as markdown
- Include total/summary row where appropriate
- Mention source PDF & page for cited data
- If asking about a company not in data, clearly state "No placement records found for [company]"

Answer:"""

PLACEMENT_PROMPT = PromptTemplate(
    template=PLACEMENT_PROMPT_TEMPLATE,
    input_variables=["structured_data", "semantic_context", "question"]
)

# ----------------------------------------------------------------
# Models
# ----------------------------------------------------------------
class Query(BaseModel):
    question: Optional[str] = Field(default=None, max_length=4_000)
    query: Optional[str] = Field(default=None, max_length=4_000)
    session_id: str = Field(default="default_user", min_length=1, max_length=128)

    def get_question(self):
        return self.question or self.query

class PlacementChatQuery(BaseModel):
    question: str = Field(min_length=1, max_length=4_000)
    session_id: str = Field(default="default_user", min_length=1, max_length=128)

class CompanySearchQuery(BaseModel):
    company: str = Field(min_length=1, max_length=200)
    years: Optional[List[int]] = None

class PackageFilterQuery(BaseModel):
    min_lpa: float = Field(gt=0, le=200)
    year: Optional[int] = None

class CompanyComparisonQuery(BaseModel):
    companies: List[str] = Field(min_length=1, max_length=20)
    years: Optional[List[int]] = None

# ----------------------------------------------------------------
# Helper: format structured data for LLM
# ----------------------------------------------------------------
def format_structured_for_llm(structured_data: dict) -> str:
    if not structured_data:
        return "No structured placement records found."

    parts = []

    def source_note(row):
        sources = row.get("sources") or ([row["source"]] if row.get("source") else [])
        pages = row.get("pages") or ([row["page"]] if row.get("page") is not None else [])
        if not sources:
            return ""
        page_note = ", ".join(str(page) for page in pages) if pages else "page not listed"
        return f"Source: {', '.join(str(source) for source in sources)} (page {page_note})"

    def salary_lpa(value):
        return f"INR {value / 100000:.2f} LPA" if isinstance(value, (int, float)) else "not reported"

    if structured_data.get("company_yearly"):
        parts.append("## Company year-wise placement data")
        for row in structured_data["company_yearly"]:
            count = row.get("studentsPlaced", 0)
            caveat = (
                f"; {row['recordsMissingStudentCount']} source record(s) have no student count, so this is a subtotal"
                if row.get("recordsMissingStudentCount") else ""
            )
            parts.append(
                f"- {row.get('_id', 'Year unavailable')}: {count} students with reported counts; "
                f"highest reported package {salary_lpa(row.get('maxSalary'))}{caveat}. {source_note(row)}"
            )

    if structured_data.get("company_statistics"):
        parts.append("## Company-wise placement data")
        for row in structured_data["company_statistics"]:
            caveat = (
                f"; {row['recordsMissingStudentCount']} source record(s) have no student count"
                if row.get("recordsMissingStudentCount") else ""
            )
            parts.append(
                f"- {row.get('_id', 'Company unavailable')}: {row.get('studentsPlaced', 0)} students "
                f"with reported counts{caveat}; highest reported package {salary_lpa(row.get('maxSalary'))}. {source_note(row)}"
            )

    if structured_data.get("total_per_year"):
        parts.append("## Total placements per year")
        for row in structured_data["total_per_year"]:
            caveat = (
                f"; {row['recordsMissingStudentCount']} source record(s) have no student count, so this is a subtotal"
                if row.get("recordsMissingStudentCount") else ""
            )
            parts.append(
                f"- {row.get('_id', 'Year unavailable')}: {row.get('totalStudents', 0)} students with reported counts "
                f"across {row.get('companiesCount', 'unknown')} companies{caveat}. {source_note(row)}"
            )

    for key, title in (("highest_packages", "Highest packages"), ("lowest_packages", "Lowest packages")):
        if structured_data.get(key):
            parts.append(f"## {title}")
            for row in structured_data[key]:
                amount = row.get("maxSalary", row.get("minSalary"))
                company = row.get("company", row.get("topCompany", "Company not reported"))
                parts.append(
                    f"- {row.get('_id', 'Year unavailable')}: {salary_lpa(amount)} at {company}. {source_note(row)}"
                )

    if structured_data.get("companies_above_package"):
        parts.append("## Companies above package threshold")
        for row in structured_data["companies_above_package"]:
            parts.append(
                f"- {row.get('company', 'Company unavailable')} ({row.get('year', 'year unavailable')}): "
                f"{salary_lpa(row.get('salary'))}. {source_note(row)}"
            )

    if structured_data.get("internships"):
        parts.append("## Internship data (separate from full-time placements)")
        for row in structured_data["internships"]:
            stipend = row.get("stipend")
            stipend_text = f"INR {stipend:,.0f}/month" if isinstance(stipend, (int, float)) else "not reported"
            parts.append(
                f"- {row.get('company', 'Company unavailable')} ({row.get('year', 'year unavailable')}): "
                f"stipend {stipend_text}. {source_note(row)}"
            )

    if "companies_every_year" in structured_data:
        rows = structured_data["companies_every_year"]
        names = [row.get("company", "") for row in rows]
        parts.append(f"## Companies present every year: {', '.join(names) or 'None found'}")
        for row in rows:
            parts.append(f"- {row.get('company', 'Company unavailable')}: {source_note(row)}")

    for key, rows in structured_data.items():
        if key.startswith("top_recruiter_"):
            year = key.rsplit("_", 1)[-1]
            parts.append(f"## Top recruiters in {year}")
            for index, row in enumerate(rows[:5], 1):
                parts.append(
                    f"{index}. {row.get('_id', 'Company unavailable')}: {row.get('total', 'N/A')} students. {source_note(row)}"
                )

    return "\n".join(part for part in parts if part.strip()) or "No matching structured records found."

def format_semantic_for_llm(semantic_docs: list) -> str:
    if not semantic_docs:
        return "No matching PDF chunks found."
    parts = []
    for doc in semantic_docs:
        parts.append(
            f"[Source: {doc.get('source', '?')}, Page {doc.get('page', '?')}, Year {doc.get('year', '?')}]\n"
            f"{doc.get('text', '')}"
        )
    return "\n\n---\n\n".join(parts)

def resolve_pdf_path(pdf_filename: str) -> Path:
    """Resolve an uploaded-data filename without allowing directory traversal."""
    filename = Path(pdf_filename)
    if filename.name != pdf_filename or filename.suffix.lower() != ".pdf":
        raise HTTPException(status_code=400, detail="pdf_filename must be a PDF filename only")

    base_dir = Path(DEFAULT_PDF_DIR).resolve()
    pdf_path = (base_dir / filename.name).resolve()
    if pdf_path.parent != base_dir:
        raise HTTPException(status_code=400, detail="Invalid PDF filename")
    return pdf_path

def resolve_pdf_directory(pdf_dir: Optional[str]) -> str:
    """Keep processing scoped to the project's College_Data directory."""
    if not pdf_dir:
        return DEFAULT_PDF_DIR

    base_dir = Path(DEFAULT_PDF_DIR).resolve()
    candidate = Path(pdf_dir).resolve()
    try:
        candidate.relative_to(base_dir)
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail="pdf_dir must be College_Data or one of its subdirectories",
        )
    return str(candidate)

# ----------------------------------------------------------------
# Routes
# ----------------------------------------------------------------
@app.get("/")
def read_root():
    return {"message": "CVR Placement Intelligence API v2.0 - Online", "status": "ok"}

@app.get("/health")
def health_check():
    """Report local Ollama, Atlas, and Atlas Search readiness without exposing credentials."""
    ollama_status = check_ollama_status()
    client = get_global_mongo_client()
    mongo_connected = client is not None
    index_status = vector_index_status(client[DB_NAME]) if client else {
        "name": "placement_vector_index",
        "ready": False,
        "status": "unavailable",
        "message": "MongoDB is unavailable.",
    }
    ready = bool(
        ollama_status["available"]
        and ollama_status["model_installed"]
        and mongo_connected
        and index_status["ready"]
    )
    body = {
        "status": "ready" if ready else "degraded",
        "provider": "ollama",
        "ollama": ollama_status,
        "mongodb": {"connected": mongo_connected, "database": DB_NAME},
        "vector_search": index_status,
        "embedding": {"model": EMBEDDING_MODEL, "dimensions": EMBEDDING_DIMENSIONS},
    }
    return JSONResponse(status_code=200 if ready else 503, content=body)

# ---- Original /chat (general college RAG) ----
@app.post("/chat")
async def chat(query: Query):
    global vector_db
    if not vector_db:
        vector_db = load_vector_db()
    if not vector_db or not llm:
        raise HTTPException(status_code=503, detail="RAG system components missing")
    
    try:
        user_question = query.get_question()
        if not user_question:
            raise HTTPException(status_code=400, detail="No question provided")
        
        history = get_chat_history_store(query.session_id)
        chat_history_msgs = history.messages
        history_text = ""
        for msg in chat_history_msgs[-10:]:
            role = "User" if msg.type == "human" else "Assistant"
            history_text += f"{role}: {msg.content}\n"
        
        standalone_question = user_question
        if chat_history_msgs:
            try:
                condense_prompt = f"Given the conversation and follow up question, rephrase as standalone question.\n\nChat History:\n{history_text}\nFollow Up: {user_question}\nStandalone question:"
                res = invoke_llm(condense_prompt)
                standalone_question = res.content if hasattr(res, "content") else str(res)
            except Exception:
                pass
        
        retriever = get_retriever(vector_db)
        docs = retriever.invoke(standalone_question) if retriever else []
        
        context_parts = []
        for doc in docs:
            source = os.path.basename(doc.metadata.get("source", "unknown"))
            context_parts.append(f"Source: {source}\nContent: {doc.page_content}")
        context_text = "\n\n".join(context_parts) or "No specific records found."
        
        formatted = QA_PROMPT.format(context=context_text, chat_history=history_text or "No previous conversation.", question=user_question)
        ai_response = invoke_llm(formatted)
        answer = ai_response.content if hasattr(ai_response, "content") else str(ai_response)
        answer = answer.strip()
        
        source_val = "general"
        if docs:
            source_val = os.path.basename(docs[0].metadata.get("source", "College Records"))
        
        history.add_user_message(user_question)
        history.add_ai_message(answer)
        
        return {"question": user_question, "answer": answer, "source": source_val}
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("General chat request failed [%s]", type(e).__name__)
        raise HTTPException(status_code=500, detail="The chat request failed.") from None

# Alias
@app.post("/ask")
async def ask(query: Query):
    return await chat(query)

# ---- Placement Intelligence Chat ----
@app.post("/placement/chat")
async def placement_chat(query: PlacementChatQuery):
    """
    Hybrid RAG chatbot for placement queries.
    Combines MongoDB Atlas Vector Search + structured aggregation.
    """
    if not llm:
        raise HTTPException(status_code=503, detail="LLM not available")
    
    try:
        client = get_global_mongo_client()
        if not client:
            raise HTTPException(status_code=503, detail="Database not available")
        
        db = client[DB_NAME]
        
        # Hybrid retrieval
        retrieval = hybrid_retrieve(db, query.question)

        # Avoid asking the model to fill gaps when neither structured records nor
        # a source PDF chunk matched the question.
        has_structured_matches = any(
            isinstance(value, list) and bool(value)
            for value in retrieval["structured_data"].values()
        )
        if not has_structured_matches and not retrieval["semantic_docs"]:
            answer = "I could not find this information in the available placement records."
            history = get_chat_history_store(query.session_id)
            history.add_user_message(query.question)
            history.add_ai_message(answer)
            return {
                "question": query.question,
                "answer": answer,
                "sources": [],
                "intent": retrieval["intent"],
                "structured_data": {},
            }
        
        structured_text = format_structured_for_llm(retrieval["structured_data"])
        semantic_text = format_semantic_for_llm(retrieval["semantic_docs"])
        
        # Get chat history
        history = get_chat_history_store(query.session_id)
        chat_msgs = history.messages[-6:]
        history_text = ""
        for msg in chat_msgs:
            role = "User" if msg.type == "human" else "Assistant"
            history_text += f"{role}: {msg.content}\n"
        
        # Build prompt
        prompt_text = PLACEMENT_PROMPT.format(
            structured_data=structured_text,
            semantic_context=semantic_text,
            question=query.question,
        )
        
        if history_text:
            prompt_text = f"Previous conversation:\n{history_text}\n\n{prompt_text}"
        
        ai_response = invoke_llm(prompt_text)
        answer = ai_response.content if hasattr(ai_response, "content") else str(ai_response)
        answer = answer.strip()
        
        # Collect sources
        sources = set()
        for doc in retrieval["semantic_docs"]:
            if doc.get("source"):
                sources.add(f"{doc['source']} (p.{doc.get('page', '?')})")
        for rows in retrieval["structured_data"].values():
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                source_values = row.get("sources") or ([row["source"]] if row.get("source") else [])
                page_values = row.get("pages") or ([row["page"]] if row.get("page") is not None else [])
                for source in source_values:
                    if page_values:
                        for page in page_values:
                            sources.add(f"{source} (p.{page})")
                    else:
                        sources.add(str(source))
        
        # Save to history
        history.add_user_message(query.question)
        history.add_ai_message(answer)
        
        return {
            "question": query.question,
            "answer": answer,
            "sources": list(sources),
            "intent": retrieval["intent"],
            "structured_data": retrieval["structured_data"],
        }
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Placement chat request failed [%s]", type(e).__name__)
        raise HTTPException(status_code=500, detail="The placement chat request failed.") from None

# ---- PDF Processing ----
@app.post("/placement/process")
async def trigger_processing(background_tasks: BackgroundTasks, pdf_dir: str = None):
    """Trigger background processing of all placement PDFs."""
    dir_to_process = resolve_pdf_directory(pdf_dir)
    job_id = f"job_{uuid4().hex}"
    processing_status[job_id] = {"status": "running", "results": [], "pdf_dir": dir_to_process}
    
    def run_processing():
        try:
            results = process_all_pdfs(dir_to_process)
            processing_status[job_id]["status"] = "completed"
            processing_status[job_id]["results"] = results
        except Exception as e:
            processing_status[job_id]["status"] = "failed"
            processing_status[job_id]["error"] = "PDF processing failed. Check the backend log for the error type."
            logger.error("Bulk PDF processing failed [%s]", type(e).__name__)
    
    background_tasks.add_task(run_processing)
    return {"job_id": job_id, "status": "started", "pdf_dir": dir_to_process}

@app.get("/placement/process/status/{job_id}")
async def get_processing_status(job_id: str):
    """Get status of a processing job."""
    if job_id not in processing_status:
        raise HTTPException(status_code=404, detail="Job not found")
    return processing_status[job_id]

@app.post("/placement/process-single")
async def process_single_pdf(background_tasks: BackgroundTasks, year: Optional[int] = None, pdf_filename: str = None):
    """Process a single PDF by filename."""
    if not pdf_filename:
        raise HTTPException(status_code=400, detail="pdf_filename is required")
    
    pdf_path = resolve_pdf_path(pdf_filename)
    if not pdf_path.is_file():
        raise HTTPException(status_code=404, detail=f"File not found: {pdf_filename}")
    
    job_id = f"job_{uuid4().hex}"
    processing_status[job_id] = {"status": "running", "filename": pdf_filename}
    
    def run():
        try:
            result = process_pdf(str(pdf_path), year=year)
            processing_status[job_id].update({"status": "completed" if result.get("success") else "failed", **result})
        except Exception as e:
            processing_status[job_id]["status"] = "failed"
            processing_status[job_id]["error"] = "PDF processing failed. Check the backend log for the error type."
            logger.error("Single PDF processing failed [%s]", type(e).__name__)
    
    background_tasks.add_task(run)
    return {"job_id": job_id, "status": "started"}

@app.get("/placement/pdf-files")
async def list_pdf_files():
    """List available placement PDF files."""
    if not os.path.exists(DEFAULT_PDF_DIR):
        return {"files": [], "directory": DEFAULT_PDF_DIR}
    
    files = []
    for f in os.listdir(DEFAULT_PDF_DIR):
        if f.lower().endswith(".pdf"):
            path = os.path.join(DEFAULT_PDF_DIR, f)
            files.append({
                "filename": f,
                "size_kb": round(os.path.getsize(path) / 1024, 1),
                "is_placement": "placement" in f.lower(),
            })
    return {"files": sorted(files, key=lambda x: x["filename"]), "directory": DEFAULT_PDF_DIR}

# ---- Stats & Search ----
@app.get("/placement/stats")
async def get_placement_stats():
    """Overall placement statistics dashboard."""
    client = get_global_mongo_client()
    if not client:
        raise HTTPException(status_code=503, detail="Database not available")
    
    db = client[DB_NAME]
    coll = db[RECORDS_COLLECTION]
    
    try:
        total_records = coll.count_documents({})
        total_companies = len(coll.distinct("company", {"isInternship": {"$ne": True}}))
        available_years = sorted(year for year in coll.distinct("year") if isinstance(year, int))
        
        # Total placements per year
        per_year = list(coll.aggregate([
            {"$match": {"isInternship": {"$ne": True}}},
            {"$group": {
                "_id": "$year",
                "total": {"$sum": {"$cond": [{"$isNumber": "$studentsPlaced"}, "$studentsPlaced", 0]}},
                "recordsMissingStudentCount": {"$sum": {"$cond": [{"$isNumber": "$studentsPlaced"}, 0, 1]}},
                "recordCount": {"$sum": 1},
                "companies": {"$addToSet": "$company"},
                "maxSalary": {"$max": "$salary"},
            }},
            {"$project": {
                "year": "$_id",
                "total": 1,
                "recordsMissingStudentCount": 1,
                "recordCount": 1,
                "companiesCount": {"$size": "$companies"},
                "maxSalary": 1,
            }},
            {"$sort": {"_id": 1}},
        ]))
        
        # Overall max salary
        max_sal_doc = coll.find_one(
            {"salary": {"$ne": None}, "isInternship": {"$ne": True}},
            sort=[("salary", -1)]
        )
        max_salary = max_sal_doc.get("salary") if max_sal_doc else None
        max_salary_company = max_sal_doc.get("company") if max_sal_doc else None
        
        return {
            "totalRecords": total_records,
            "totalCompanies": total_companies,
            "availableYears": available_years,
            "perYear": per_year,
            "overallMaxSalary": max_salary,
            "overallMaxSalaryCompany": max_salary_company,
        }
    except Exception as e:
        logger.error("Placement stats query failed [%s]", type(e).__name__)
        raise HTTPException(status_code=500, detail="Placement statistics could not be loaded.") from None

@app.get("/placement/company/{company_name}")
async def get_company_placements(company_name: str, year: Optional[int] = None):
    """Get placement history for a specific company."""
    client = get_global_mongo_client()
    if not client:
        raise HTTPException(status_code=503, detail="Database not available")

    db = client[DB_NAME]
    if not company_name.strip() or len(company_name) > 200:
        raise HTTPException(status_code=400, detail="company_name must be between 1 and 200 characters")
    years_list = [year] if year else None

    try:
        target = normalize_company_name(company_name)
        query = {
            "$or": [
                {"company": {"$regex": re.escape(company_name), "$options": "i"}},
                {"originalCompanyName": {"$regex": re.escape(company_name), "$options": "i"}},
                {"normalizedCompany": target},
            ]
        }
        if years_list:
            query["year"] = {"$in": years_list}
        coll = db[RECORDS_COLLECTION]
        yearly_data = query_company_yearly(db, company_name, years_list)

        raw_records = list(coll.find({**query, "isInternship": {"$ne": True}}, {"_id": 0}).sort("year", 1))

        return {
            "company": company_name,
            "normalizedCompany": target,
            "yearlyAggregated": yearly_data,
            "records": raw_records,
        }
    except Exception as e:
        logger.error("Company query failed [%s]", type(e).__name__)
        raise HTTPException(status_code=500, detail="Company placement records could not be loaded.") from None

@app.get("/placement/companies")
async def search_companies(q: str = "", year: Optional[int] = None, limit: int = 50):
    """Search companies by name."""
    client = get_global_mongo_client()
    if not client:
        raise HTTPException(status_code=503, detail="Database not available")

    db = client[DB_NAME]
    coll = db[RECORDS_COLLECTION]

    limit = max(1, min(limit, 100))
    match = {"isInternship": {"$ne": True}}
    if q:
        normalized_q = normalize_company_name(q.strip())
        match["$or"] = [
            {"company": {"$regex": re.escape(q.strip()), "$options": "i"}},
            {"originalCompanyName": {"$regex": re.escape(q.strip()), "$options": "i"}},
            {"normalizedCompany": normalized_q},
        ]
    if year:
        match["year"] = year

    pipeline = [
        {"$match": match},
        {"$group": {
            "_id": "$company",
            "years": {"$addToSet": "$year"},
            "totalStudents": {"$sum": {"$ifNull": ["$studentsPlaced", 0]}},
            "maxSalary": {"$max": "$salary"},
        }},
        {"$sort": {"_id": 1}},
        {"$limit": limit},
    ]

    results = list(coll.aggregate(pipeline))
    return {"companies": results, "count": len(results)}

@app.get("/placement/year/{year}")
async def get_year_placements(year: int):
    """Get all placement data for a specific year."""
    client = get_global_mongo_client()
    if not client:
        raise HTTPException(status_code=503, detail="Database not available")
    
    db = client[DB_NAME]
    coll = db[RECORDS_COLLECTION]
    
    records = list(coll.find({"year": year, "isInternship": {"$ne": True}}, {"_id": 0}).sort("company", 1))
    top_recruiters = query_top_recruiter_per_year(db, year)
    highest_pkg = query_highest_package(db, year)
    
    return {
        "year": year,
        "records": records,
        "topRecruiters": top_recruiters[:10],
        "highestPackage": highest_pkg,
        "totalRecords": len(records),
    }

@app.get("/placement/highest-packages")
async def get_highest_packages(year: Optional[int] = None):
    """Get highest packages, optionally filtered by year."""
    client = get_global_mongo_client()
    if not client:
        raise HTTPException(status_code=503, detail="Database not available")
    
    db = client[DB_NAME]
    
    if year:
        data = query_highest_package(db, year)
    else:
        data = query_highest_packages_all_years(db)
    
    return {"data": data}

@app.get("/placement/companies-every-year")
async def get_companies_every_year():
    """Companies that visited every available year."""
    client = get_global_mongo_client()
    if not client:
        raise HTTPException(status_code=503, detail="Database not available")
    
    db = client[DB_NAME]
    data = query_companies_every_year(db)
    return {"companies": data}

@app.get("/placement/internships")
async def get_internships(year: Optional[int] = None):
    """Internship opportunities with stipends."""
    client = get_global_mongo_client()
    if not client:
        raise HTTPException(status_code=503, detail="Database not available")
    
    db = client[DB_NAME]
    coll = db[RECORDS_COLLECTION]
    
    match = {"internshipStipend": {"$type": "number"}}
    if year:
        match["year"] = year
    
    records = list(coll.find(match, {"_id": 0}).sort([("year", 1), ("company", 1)]))
    return {"internships": records, "count": len(records)}

@app.post("/placement/packages-above")
async def get_packages_above(body: PackageFilterQuery):
    """Companies offering packages above a threshold LPA."""
    client = get_global_mongo_client()
    if not client:
        raise HTTPException(status_code=503, detail="Database not available")
    
    db = client[DB_NAME]
    data = query_companies_above_package(db, body.min_lpa, body.year)
    return {"data": data, "min_lpa": body.min_lpa}

@app.post("/placement/compare")
async def compare_companies(body: CompanyComparisonQuery):
    """Compare multiple companies across years."""
    client = get_global_mongo_client()
    if not client:
        raise HTTPException(status_code=503, detail="Database not available")
    
    db = client[DB_NAME]
    result = {}
    
    for company in body.companies:
        clean_company = company.strip()
        if not clean_company or len(clean_company) > 200:
            raise HTTPException(status_code=400, detail="Each company name must be between 1 and 200 characters")
        result[clean_company] = query_company_yearly(db, clean_company, body.years)
    
    return {"comparison": result}

@app.get("/placement/vector-search-test")
async def test_vector_search(q: str = "Google placements"):
    """Test vector search connectivity."""
    client = get_global_mongo_client()
    if not client:
        raise HTTPException(status_code=503, detail="Database not available")
    
    db = client[DB_NAME]
    index = vector_index_status(db)
    if not index["ready"]:
        return {"status": index["status"], "vector_index": index, "results": []}
    try:
        docs = vector_search(db, q, limit=3)
    except Exception as exc:
        logger.error("Vector search check failed [%s]", type(exc).__name__)
        raise HTTPException(status_code=503, detail="Vector Search could not run.") from None
    return {"status": "ok" if docs else "no_results", "vector_index": index, "results": docs}

# ---- History & Sessions (unchanged) ----
@app.get("/history")
async def get_history(session_id: str = "default_user"):
    try:
        history = get_chat_history_store(session_id)
        messages = history.messages
        return {"history": [{"role": "user" if m.type == "human" else "assistant", "content": m.content} for m in messages]}
    except Exception as e:
        return {"history": []}

@app.get("/sessions")
async def get_sessions():
    try:
        client = get_global_mongo_client()
        if not client:
            return {"sessions": []}
        db = client[DB_NAME]
        collection = db[COLLECTION_NAME]
        sessions = collection.distinct("SessionId")
        session_list = []
        
        for s_id in sessions:
            if not s_id or s_id == "default_user":
                continue
            first_doc = collection.find_one({"SessionId": s_id}, sort=[("_id", 1)])
            label = "New Conversation"
            if first_doc and "History" in first_doc:
                try:
                    history = first_doc["History"]
                    if isinstance(history, str):
                        history = json.loads(history)
                    if isinstance(history, list) and history:
                        msg = history[0]
                        content = msg.get("data", {}).get("content", "") if isinstance(msg, dict) else str(msg)
                        if content:
                            label = content[:40] + ("..." if len(content) > 40 else "")
                except Exception:
                    pass
            session_list.append({"id": s_id, "label": label})
        
        return {"sessions": session_list[::-1]}
    except Exception as e:
        return {"sessions": []}

@app.get("/placement/db-status")
async def db_status():
    """Check database connectivity and collection status."""
    client = get_global_mongo_client()
    if not client:
        return {"connected": False, "error": "MongoDB connection failed"}
    
    db = client[DB_NAME]
    
    try:
        records_count = db[RECORDS_COLLECTION].count_documents({})
        docs_count = db[DOCUMENTS_COLLECTION].count_documents({})
        chat_count = db[COLLECTION_NAME].count_documents({})
        available_years = sorted(db[RECORDS_COLLECTION].distinct("year"))
        
        return {
            "connected": True,
            "database": DB_NAME,
            "collections": {
                "placement_records": records_count,
                "placement_documents": docs_count,
                "chat_history": chat_count,
            },
            "available_years": available_years,
            "faiss_loaded": vector_db is not None,
            "vector_search": vector_index_status(db),
            "embedding": {"model": EMBEDDING_MODEL, "dimensions": EMBEDDING_DIMENSIONS},
        }
    except Exception as e:
        logger.error("MongoDB status query failed [%s]", type(e).__name__)
        return {"connected": True, "error": "MongoDB status query failed."}

if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PORT", 8001))
    logger.info(f"Starting CVR Placement Intelligence API on port {port}...")
    uvicorn.run(app, host="0.0.0.0", port=port)
