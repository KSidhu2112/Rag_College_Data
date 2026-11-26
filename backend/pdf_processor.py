"""
PDF Processing Pipeline for CVR College Placement Data
Extracts text, tables, company names, salary/stipend info, and generates embeddings.
Stores structured records in placement_records and text chunks in placement_documents.
"""

import os
import re
import logging
from typing import Optional
import certifi

import pdfplumber
from sentence_transformers import SentenceTransformer
from pymongo import MongoClient
from dotenv import load_dotenv

# Load env
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MONGO_URI = os.getenv("MONGO_URI")
DB_NAME = os.getenv("DB_NAME", "learnhub_db")
RECORDS_COLLECTION = os.getenv("PLACEMENT_RECORDS_COLLECTION", "placement_records")
DOCUMENTS_COLLECTION = os.getenv("PLACEMENT_DOCUMENTS_COLLECTION", "placement_documents")
EMBEDDING_MODEL_NAME = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
EMBEDDING_DIMENSIONS = 384

# --- Singleton embedding model ---
_embedding_model: Optional[SentenceTransformer] = None

def get_embedding_model() -> SentenceTransformer:
    global _embedding_model
    if _embedding_model is None:
        logger.info(f"Loading embedding model: {EMBEDDING_MODEL_NAME}")
        _embedding_model = SentenceTransformer(EMBEDDING_MODEL_NAME)
        logger.info("Embedding model loaded.")
    return _embedding_model

def generate_embedding(text: str) -> list:
    model = get_embedding_model()
    embedding = model.encode(text, normalize_embeddings=True)
    if len(embedding) != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"Embedding model returned {len(embedding)} dimensions; expected {EMBEDDING_DIMENSIONS}"
        )
    return embedding.tolist()

# --- MongoDB client ---
def get_mongo_client():
    if not MONGO_URI:
        raise RuntimeError("MONGO_URI is not configured")

    opts = {
        "serverSelectionTimeoutMS": 10000,
        "connectTimeoutMS": 10000,
        "appName": "PlacementProcessor",
    }
    # Atlas requires TLS, while a local mongodb:// deployment generally does
    # not. Never disable certificate validation for an Atlas connection.
    if MONGO_URI.startswith("mongodb+srv://") or ".mongodb.net" in MONGO_URI:
        opts["tls"] = True
        opts["tlsCAFile"] = certifi.where()
    return MongoClient(MONGO_URI, **opts)

# ----------------------------------------------------------------
# Year extraction helpers
# ----------------------------------------------------------------
YEAR_PATTERNS = [
    # Filename: "Placements 2026.pdf" -> 2026
    r"Placements\s+(\d{4})",
    # Academic year in text: "2025-26" -> 2026
    r"20(\d{2})-(\d{2})",
    # Plain 4-digit year
    r"\b(202[1-6])\b",
]

def extract_year_from_filename(filename: str) -> Optional[int]:
    """Try to extract placement year from filename like 'Placements 2026.pdf'."""
    match = re.search(r"Placements\s+(\d{4})", filename, re.IGNORECASE)
    if match:
        return int(match.group(1))
    match = re.search(r"(\d{4})", filename)
    if match:
        y = int(match.group(1))
        if 2021 <= y <= 2030:
            return y
    return None

def academic_year_string(year: int) -> str:
    """Convert calendar year to academic year string: 2026 -> '2025-26'"""
    return f"{year-1}-{str(year)[2:]}"

# ----------------------------------------------------------------
# Salary / package normalization
# ----------------------------------------------------------------
SALARY_PATTERNS = [
    # "55 LPA", "5.5 LPA", "55LPA"
    r"(\d+(?:\.\d+)?)\s*LPA",
    # "₹5,50,000" or "Rs.550000"
    r"(?:₹|Rs\.?)\s*([\d,]+)",
    # Comma-formatted INR values without a currency prefix (including Indian grouping).
    r"([\d,]{5,}(?:\.\d+)?)\s*(?:/annum|per annum|p\.a\.)?",
]

STIPEND_PATTERNS = [
    r"(?:Rs\.?)\s*([\d,]+)",
    r"stipend[^₹\d]*(?:₹|Rs\.?)?\s*([\d,]+)",
    r"(\d{3,6})\s*(?:/month|per month|pm)\b",
    r"internship[^₹\d]*(?:₹|Rs\.?)?\s*([\d,]+)",
]

def parse_salary(text: str) -> Optional[float]:
    """Return salary in INR (annual). Returns None if not found."""
    for pat in SALARY_PATTERNS:
        match = re.search(pat, text, re.IGNORECASE)
        if match:
            raw = match.group(1).replace(",", "")
            val = float(raw)
            # If LPA pattern, convert to rupees
            if re.search(r"LPA", pat, re.IGNORECASE):
                val = val * 100_000
            # Sanity: ignore values < 10,000 (likely page numbers)
            if val >= 10_000:
                return val
    return None

def parse_stipend(text: str) -> Optional[float]:
    """Return monthly stipend in INR. Returns None if not found."""
    for pat in STIPEND_PATTERNS:
        match = re.search(pat, text, re.IGNORECASE)
        if match:
            raw = match.group(1).replace(",", "")
            val = float(raw)
            if 1_000 <= val <= 200_000:
                return val
    return None

# ----------------------------------------------------------------
# Company name extraction
# ----------------------------------------------------------------
# Common company name indicators from placement tables
COMPANY_COLUMN_HEADERS = {"company", "organization", "employer", "recruiter", "name of company", "company name"}
COUNT_COLUMN_HEADERS = {"no.", "no. of students", "students", "selected", "offered", "placed", "count", "no of students", "number"}
SALARY_COLUMN_HEADERS = {"package", "salary", "ctc", "lpa", "annual package", "compensation"}
STIPEND_COLUMN_HEADERS = {"stipend", "monthly stipend", "internship stipend"}
ROLE_COLUMN_HEADERS = {"role", "designation", "position", "job role", "profile"}

def normalize_header(text: str) -> str:
    value = re.sub(r"[^a-z0-9]+", " ", str(text).lower())
    return re.sub(r"\s+", " ", value).strip()

def find_col_idx(headers: list, keywords: set) -> int:
    """Find a semantic column without mistaking serial numbers for student counts."""
    for i, raw_header in enumerate(headers):
        header = normalize_header(raw_header)
        if not header or re.match(r"^(s no|sl no|serial|sr no|sno)\b", header):
            continue
        if keywords == COMPANY_COLUMN_HEADERS:
            matches = bool(re.search(r"\b(company|employer|recruiter|organization|organisation)\b", header))
        elif keywords == COUNT_COLUMN_HEADERS:
            has_count_subject = bool(re.search(r"\b(student|candidate|selectee|offer)\w*\b", header))
            has_count_word = bool(re.search(r"\b(no|number|count|selected|placed|offered|recruited|total)\b", header))
            explicit_selected_count = bool(
                re.search(r"\b(number|no)\b.*\b(selected|placed|offered|recruited)\b", header)
            )
            matches = (
                (has_count_subject and has_count_word)
                or explicit_selected_count
                or header in {"students", "selected", "placed", "count"}
            )
        elif keywords == SALARY_COLUMN_HEADERS:
            matches = bool(re.search(r"\b(package|salary|ctc|lpa|compensation|remuneration)\b", header))
        elif keywords == STIPEND_COLUMN_HEADERS:
            matches = "stipend" in header
        elif keywords == ROLE_COLUMN_HEADERS:
            matches = bool(re.search(r"\b(role|designation|position|profile)\b", header))
        else:
            matches = header in keywords
        if matches:
            return i
    return -1

def normalize_company_name(name: str) -> str:
    """Normalize company names for safe matching while preserving the original label."""
    if name is None:
        return ""
    value = str(name).strip()
    if not value:
        return ""
    value = value.replace("&", " and ")
    value = re.sub(r"\s+", " ", value)
    value = re.sub(r"[()\[\]{}<>]+", " ", value)
    value = re.sub(r"[^a-zA-Z0-9\s]", " ", value)
    value = re.sub(r"\s+", " ", value).strip().lower()
    return value


def clean_company_name(name: str) -> str:
    """Clean up extracted company name while preserving the original display name."""
    if not name:
        return ""
    value = str(name).strip()
    value = re.sub(r"^\d+[\.)\]]?\s*", "", value)
    value = re.sub(r"\s+", " ", value)
    value = value.strip(" -_:/\\")
    return value.strip()


def extract_number(text) -> Optional[int]:
    """Extract integer from cell text."""
    if text is None:
        return None
    match = re.search(r"\d+", str(text))
    if match:
        val = int(match.group())
        # Sanity: too large numbers are probably salaries, not student counts
        if val <= 2000:
            return val
    return None

def infer_year_from_text(text: str, report_year: Optional[int] = None) -> Optional[int]:
    """Infer the actual placement year from row/page text without trusting the PDF filename blindly."""
    if text is None:
        return None
    haystack = text.strip()
    if not haystack:
        return None

    matches = []
    for pattern in [
        r"\b(202[1-6])\b",
        r"20(\d{2})[-–]?(\d{2})",
        r"\b(202[1-6])[-–](?:20)?(\d{2})\b",
    ]:
        for match in re.finditer(pattern, haystack, re.IGNORECASE):
            if pattern.startswith("20") and "-" in match.group(0):
                year = int(match.group(1))
                if 2021 <= year <= 2026:
                    matches.append(year)
            else:
                year = int(match.group(1))
                if 2021 <= year <= 2026:
                    matches.append(year)

    if matches:
        from collections import Counter
        counts = Counter(matches)
        return max(counts.items(), key=lambda item: (item[1], item[0]))[0]

    return report_year if 2021 <= (report_year or 0) <= 2026 else None

# ----------------------------------------------------------------
# PDF Table Extraction
# ----------------------------------------------------------------
def extract_placement_records_from_pdf(pdf_path: str, year: int) -> list:
    """
    Extract placement records from a PDF using pdfplumber.
    Returns list of dicts with keys: company, year, academicYear, studentsPlaced,
    salary, internshipStipend, source, page, role.
    """
    records = []
    source = os.path.basename(pdf_path)
    report_year = year
    continued_columns = None

    logger.info(f"Processing {source} (report year: {report_year})")

    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page_num, page in enumerate(pdf.pages, start=1):
                page_text = page.extract_text() or ""
                page_year = infer_year_from_text(page_text, report_year)
                tables = page.extract_tables()

                for table in tables:
                    if not table or len(table) < 2:
                        continue

                    headers = [str(h) if h else "" for h in table[0]]
                    company_col = find_col_idx(headers, COMPANY_COLUMN_HEADERS)
                    count_col = find_col_idx(headers, COUNT_COLUMN_HEADERS)
                    salary_col = find_col_idx(headers, SALARY_COLUMN_HEADERS)
                    stipend_col = find_col_idx(headers, STIPEND_COLUMN_HEADERS)
                    role_col = find_col_idx(headers, ROLE_COLUMN_HEADERS)
                    has_header = company_col != -1
                    if has_header:
                        continued_columns = (company_col, count_col, salary_col, stipend_col, role_col, len(headers))
                    elif continued_columns and len(headers) == continued_columns[5]:
                        company_col, count_col, salary_col, stipend_col, role_col, _ = continued_columns
                    else:
                        continue

                    rows = table[1:] if has_header else table
                    for row in rows:
                        if not row or all(c is None or str(c).strip() == "" for c in row):
                            continue

                        company_name = clean_company_name(row[company_col])
                        if not company_name or len(company_name) < 2:
                            continue
                        if normalize_header(company_name) in {"total", "grand total", "subtotal"}:
                            continue
                        if normalize_header(company_name) in COMPANY_COLUMN_HEADERS:
                            continue

                        students_placed = None
                        if count_col != -1 and count_col < len(row):
                            students_placed = extract_number(row[count_col])

                        salary = None
                        if salary_col != -1 and salary_col < len(row):
                            salary = parse_salary(str(row[salary_col])) or parse_salary(" ".join(str(c) for c in row if c))
                        else:
                            row_text = " ".join(str(c) for c in row if c)
                            salary = parse_salary(row_text)

                        stipend = None
                        if stipend_col != -1 and stipend_col < len(row):
                            stipend = parse_stipend(str(row[stipend_col]))

                        role = None
                        if role_col != -1 and role_col < len(row):
                            role = str(row[role_col]).strip() if row[role_col] else None

                        actual_year = infer_year_from_text(" ".join(str(c) for c in row if c), page_year or report_year)
                        is_internship = stipend is not None and salary is None
                        record = {
                            "company": company_name,
                            "originalCompanyName": company_name,
                            "normalizedCompany": normalize_company_name(company_name),
                            "reportYear": report_year,
                            "year": actual_year,
                            "academicYear": academic_year_string(actual_year) if actual_year else None,
                            "studentsPlaced": students_placed,
                            "salary": salary,
                            "internshipStipend": None,
                            "hasInternship": stipend is not None,
                            "role": role,
                            "source": source,
                            "page": page_num,
                        }

                        if stipend is not None:
                            record["internshipStipend"] = stipend
                        record["isInternship"] = is_internship

                        records.append(record)
                        logger.debug(f"  Record: {company_name} | year={actual_year} | students={students_placed} | salary={salary}")

    except Exception as e:
        logger.error("PDF table extraction failed for %s [%s]", source, type(e).__name__)
        raise ValueError(f"Could not read placement PDF {source}") from None

    return records


def extract_text_chunks_from_pdf(pdf_path: str, year: int) -> list:
    """
    Extract text chunks from PDF pages for vector search.
    Returns list of dicts: text, company (best guess), year, source, page, embedding.
    """
    source = os.path.basename(pdf_path)
    report_year = year
    chunks_out = []

    try:
        with pdfplumber.open(pdf_path) as pdf:
            for page_num, page in enumerate(pdf.pages, start=1):
                page_text = page.extract_text() or ""
                page_year = infer_year_from_text(page_text, report_year)
                tables = page.extract_tables()
                for table in tables:
                    if table:
                        for row in table:
                            if row:
                                page_text += " | ".join(str(c) for c in row if c) + "\n"
                page_text = page_text.strip()
                if not page_text:
                    continue

                for chunk in chunk_text(page_text):
                    if len(chunk.strip()) < 30:
                        continue
                    company_guess = extract_company_from_text(chunk)
                    inferred_year = infer_year_from_text(chunk, page_year or report_year)
                    chunk_doc = {
                        "text": chunk,
                        "company": company_guess,
                        "originalCompanyName": company_guess,
                        "normalizedCompany": normalize_company_name(company_guess) if company_guess else "",
                        "year": inferred_year,
                        "reportYear": report_year,
                        "academicYear": academic_year_string(inferred_year) if inferred_year else None,
                        "source": source,
                        "page": page_num,
                        "embedding": [],
                    }
                    chunks_out.append(chunk_doc)

    except Exception as e:
        logger.error("PDF text extraction failed for %s [%s]", source, type(e).__name__)
        raise ValueError(f"Could not extract text from placement PDF {source}") from None

    return chunks_out


def store_records(records: list, collection) -> int:
    """Store placement_records, skip duplicates."""
    inserted = 0
    for rec in records:
        query = {
            "normalizedCompany": normalize_company_name(rec.get("company") or rec.get("originalCompanyName") or ""),
            "reportYear": rec.get("reportYear"),
            "source": rec.get("source"),
            "page": rec.get("page"),
            "year": rec.get("year"),
            "studentsPlaced": rec.get("studentsPlaced"),
            "salary": rec.get("salary"),
            "internshipStipend": rec.get("internshipStipend"),
            "role": rec.get("role"),
        }
        existing = collection.find_one(query)
        if existing:
            updates = {
                key: rec.get(key)
                for key in ("company", "originalCompanyName", "normalizedCompany", "reportYear", "year", "isInternship", "hasInternship")
                if existing.get(key) != rec.get(key)
            }
            if updates:
                collection.update_one({"_id": existing["_id"]}, {"$set": updates})
            logger.debug(f"Skipping duplicate: {rec.get('company')} {rec.get('year')} ({rec.get('source')})")
            continue

        record = dict(rec)
        if "company" in record and "originalCompanyName" not in record:
            record["originalCompanyName"] = record["company"]
        if "normalizedCompany" not in record:
            record["normalizedCompany"] = normalize_company_name(record.get("company") or record.get("originalCompanyName") or "")
        if "reportYear" not in record:
            record["reportYear"] = record.get("year")
        collection.insert_one(record)
        inserted += 1

    return inserted


def store_document_chunks(chunks: list, collection) -> int:
    """Store text chunks with embeddings, skip duplicates by (source, page, text hash)."""
    import hashlib
    if not chunks:
        return 0
    pending = []
    for chunk in chunks:
        text_hash = hashlib.md5(chunk["text"].encode()).hexdigest()
        existing = collection.find_one({
            "source": chunk["source"],
            "page": chunk["page"],
            "text_hash": text_hash,
        })
        if existing:
            continue
        chunk["text_hash"] = text_hash
        pending.append(chunk)

    if not pending:
        return 0

    logger.info("Generating %d new MiniLM embeddings", len(pending))
    encoded = get_embedding_model().encode(
        [chunk["text"] for chunk in pending],
        normalize_embeddings=True,
        batch_size=32,
        show_progress_bar=False,
    )
    if getattr(encoded, "ndim", 0) != 2 or encoded.shape[1] != EMBEDDING_DIMENSIONS:
        raise ValueError(f"Embedding model must return {EMBEDDING_DIMENSIONS} dimensions")

    for index, chunk in enumerate(pending):
        chunk["embedding"] = encoded[index].tolist()
    collection.insert_many(pending, ordered=False)
    return len(pending)

# ----------------------------------------------------------------
# Main processing function
# ----------------------------------------------------------------
def process_pdf(pdf_path: str, year: Optional[int] = None) -> dict:
    """Process a single placement PDF. Returns status dict."""
    if not os.path.isfile(pdf_path):
        return {"success": False, "error": f"PDF not found: {pdf_path}"}
    if not pdf_path.lower().endswith(".pdf"):
        return {"success": False, "error": "Only PDF files can be processed"}

    filename = os.path.basename(pdf_path)
    
    if year is None:
        year = extract_year_from_filename(filename)
    
    if year is None:
        return {"success": False, "error": f"Could not determine year from filename: {filename}"}
    
    try:
        client = get_mongo_client()
        db = client[DB_NAME]
        records_col = db[RECORDS_COLLECTION]
        docs_col = db[DOCUMENTS_COLLECTION]

        # These are ordinary lookup indexes only; Atlas Vector Search indexes
        # are inspected separately and are never created or replaced here.
        records_col.create_index([("company", 1), ("year", 1), ("source", 1)])
        docs_col.create_index([("source", 1), ("text_hash", 1)])

        # 1. Extract structured records
        records = extract_placement_records_from_pdf(pdf_path, year)
        records_inserted = store_records(records, records_col)

        # 2. Extract text chunks
        chunks = extract_text_chunks_from_pdf(pdf_path, year)
        chunks_inserted = store_document_chunks(chunks, docs_col)
    except Exception as exc:
        # PyMongo exception strings can include the connection URI.
        logger.error("Failed to process %s [%s]", filename, type(exc).__name__)
        return {
            "success": False,
            "filename": filename,
            "year": year,
            "error": "Processing failed. Check backend logs for the error type.",
        }
    finally:
        if "client" in locals():
            client.close()
    
    result = {
        "success": True,
        "filename": filename,
        "year": year,
        "academicYear": academic_year_string(year),
        "recordsExtracted": len(records),
        "recordsInserted": records_inserted,
        "chunksExtracted": len(chunks),
        "chunksInserted": chunks_inserted,
    }
    logger.info(f"Processed {filename}: {result}")
    return result

def process_all_pdfs(pdf_dir: str) -> list:
    """Process all placement PDFs in a directory."""
    results = []
    
    if not os.path.exists(pdf_dir):
        logger.error(f"PDF directory not found: {pdf_dir}")
        return [{"success": False, "error": f"Directory not found: {pdf_dir}"}]
    
    pdf_files = [f for f in os.listdir(pdf_dir) if f.lower().endswith(".pdf") and "placement" in f.lower()]
    
    if not pdf_files:
        return [{"success": False, "error": "No placement PDF files found"}]
    
    logger.info(f"Found {len(pdf_files)} placement PDFs to process")
    
    for pdf_file in sorted(pdf_files):
        pdf_path = os.path.join(pdf_dir, pdf_file)
        result = process_pdf(pdf_path)
        results.append(result)
    
    return results

if __name__ == "__main__":
    # Run from project root
    import sys
    base = os.path.dirname(BASE_DIR)
    pdf_dir = os.path.join(base, "College_Data")
    
    logger.info(f"Processing PDFs from: {pdf_dir}")
    results = process_all_pdfs(pdf_dir)
    
    for r in results:
        if r.get("success"):
            print(f"✅ {r['filename']} ({r['year']}): {r['recordsInserted']} records, {r['chunksInserted']} chunks")
        else:
            print(f"❌ {r.get('filename', 'unknown')}: {r.get('error')}")
