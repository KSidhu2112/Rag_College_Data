"""Hybrid placement retrieval using MongoDB aggregations and Atlas Vector Search."""

import logging
import os
import re
from typing import Optional

from pdf_processor import get_embedding_model, normalize_company_name

logger = logging.getLogger(__name__)

EMBEDDING_DIMENSIONS = 384
DB_NAME = os.getenv("DB_NAME", "learnhub_db")
RECORDS_COLLECTION = os.getenv("PLACEMENT_RECORDS_COLLECTION", "placement_records")
DOCUMENTS_COLLECTION = os.getenv("PLACEMENT_DOCUMENTS_COLLECTION", "placement_documents")
VECTOR_INDEX_NAME = os.getenv("VECTOR_INDEX_NAME", "placement_vector_index")
EXPECTED_YEARS = list(range(2021, 2027))


def embed_query(text: str) -> list:
    vector = get_embedding_model().encode(text, normalize_embeddings=True)
    if len(vector) != EMBEDDING_DIMENSIONS:
        raise ValueError(
            f"Embedding model returned {len(vector)} dimensions; expected {EMBEDDING_DIMENSIONS}"
        )
    return vector.tolist()


# ---------------------------------------------------------------------------
# Intent detection
# ---------------------------------------------------------------------------
KEYWORDS_COMPARISON = r"\b(compar\w*|vs\.?|versus|between|across|year.by.year|year wise)\b"
KEYWORDS_TOP = r"\b(highest|most|top|maximum|best|max)\b"
KEYWORDS_LOWEST = r"\b(lowest|minimum|min)\b"
KEYWORDS_TOTAL = r"\b(total|how many|count|number of|overall)\b"
KEYWORDS_INTERNSHIP = r"\b(internship|stipend|intern)\b"

KNOWN_COMPANIES = [
    "Texas Instruments", "Tech Mahindra", "Goldman Sachs", "Wells Fargo",
    "JP Morgan", "Morgan Stanley", "Tata Consultancy Services", "L&T",
    "Google", "Amazon", "Microsoft", "TCS", "Infosys", "Wipro",
    "Cognizant", "Accenture", "Deloitte", "Oracle", "IBM", "Salesforce",
    "Capgemini", "HCL", "Mindtree", "Mphasis", "Hexaware", "Conduent",
    "Cyient", "Persistent", "Zensar", "Goldman", "Uber", "Airbnb",
    "Flipkart", "Swiggy", "Zomato", "Paytm", "Byju's", "Freshworks",
    "Zoho", "Razorpay", "PhonePe", "Meesho", "CRED", "Dream11", "Unity",
    "Adobe", "Qualcomm", "Intel", "NVIDIA", "AMD", "Samsung", "LG",
    "Sony", "Bosch", "OpenText", "Open Text",
]


def extract_company_from_question(
    question: str, available_companies: Optional[list] = None
) -> Optional[str]:
    """Find a whole company name, preferring names already present in MongoDB."""
    candidates = list(available_companies or []) + KNOWN_COMPANIES
    seen = set()
    unique_candidates = []
    for candidate in sorted(candidates, key=len, reverse=True):
        normalized = str(candidate).strip()
        key = normalize_company_name(normalized)
        if normalized and key not in seen:
            seen.add(key)
            unique_candidates.append(normalized)
    normalized_question = normalize_company_name(question)
    for company in unique_candidates:
        company_norm = normalize_company_name(company)
        if company_norm and (company_norm in normalized_question or normalized_question in company_norm):
            return company
    return None


def extract_years_from_question(question: str) -> list:
    return sorted({int(year) for year in re.findall(r"\b(202[1-6])\b", question)})


def detect_intent(question: str, available_companies: Optional[list] = None) -> dict:
    lowered = question.lower()
    company_breakdown = bool(
        re.search(
            r"\b(each company|company[- ]wise|company by company|all companies|per company)\b",
            lowered,
        )
    )
    return {
        "is_comparison": bool(re.search(KEYWORDS_COMPARISON, lowered)),
        "is_top_query": bool(re.search(KEYWORDS_TOP, lowered)),
        "is_lowest_query": bool(re.search(KEYWORDS_LOWEST, lowered)),
        "is_total_query": bool(re.search(KEYWORDS_TOTAL, lowered)),
        "is_internship": bool(re.search(KEYWORDS_INTERNSHIP, lowered)),
        "is_company_breakdown": company_breakdown,
        "company_mentioned": extract_company_from_question(question, available_companies),
        "years_mentioned": extract_years_from_question(question),
    }


# ---------------------------------------------------------------------------
# Structured placement queries. All totals come from placement_records.
# ---------------------------------------------------------------------------
def _valid_count_sum(field: str = "$studentsPlaced") -> dict:
    return {"$cond": [{"$isNumber": field}, field, 0]}


def _missing_count_sum(field: str = "$studentsPlaced") -> dict:
    return {"$cond": [{"$isNumber": field}, 0, 1]}


def _company_query(company_name: str) -> dict:
    raw = str(company_name).strip()
    normalized = normalize_company_name(raw)
    clauses = [{"company": {"$regex": re.escape(raw), "$options": "i"}}]
    if raw:
        clauses.append({"originalCompanyName": {"$regex": re.escape(raw), "$options": "i"}})
    if normalized:
        clauses.append({"normalizedCompany": normalized})
    return {"$or": clauses}


def query_company_yearly(db, company_name: str, years: list = None) -> list:
    coll = db[RECORDS_COLLECTION]
    match = _company_query(company_name)
    match["isInternship"] = {"$ne": True}
    if years:
        match["year"] = {"$in": years}
    pipeline = [
        {"$match": match},
        {"$sort": {"salary": -1}},
        {"$group": {
            "_id": "$year",
            "studentsPlaced": {"$sum": _valid_count_sum()},
            "recordsMissingStudentCount": {"$sum": _missing_count_sum()},
            "recordCount": {"$sum": 1},
            "maxSalary": {"$max": "$salary"},
            "avgSalary": {"$avg": "$salary"},
            "sources": {"$addToSet": "$source"},
            "pages": {"$addToSet": "$page"},
        }},
        {"$sort": {"_id": 1}},
    ]
    return list(coll.aggregate(pipeline))


def query_total_placements_per_year(db, years: list = None) -> list:
    coll = db[RECORDS_COLLECTION]
    match = {"isInternship": {"$ne": True}}
    if years:
        match["year"] = {"$in": years}
    pipeline = [
        {"$match": match},
        {"$group": {
            "_id": "$year",
            "totalStudents": {"$sum": _valid_count_sum()},
            "recordsMissingStudentCount": {"$sum": _missing_count_sum()},
            "recordCount": {"$sum": 1},
            "uniqueCompanies": {"$addToSet": "$company"},
            "sources": {"$addToSet": "$source"},
            "pages": {"$addToSet": "$page"},
        }},
        {"$project": {
            "year": "$_id",
            "totalStudents": 1,
            "recordsMissingStudentCount": 1,
            "recordCount": 1,
            "companiesCount": {"$size": "$uniqueCompanies"},
            "sources": 1,
            "pages": 1,
        }},
        {"$sort": {"_id": 1}},
    ]
    return list(coll.aggregate(pipeline))


def query_company_statistics(db, year: int = None) -> list:
    coll = db[RECORDS_COLLECTION]
    match = {"isInternship": {"$ne": True}}
    if year is not None:
        match["year"] = year
    pipeline = [
        {"$match": match},
        {"$group": {
            "_id": "$company",
            "studentsPlaced": {"$sum": _valid_count_sum()},
            "recordsMissingStudentCount": {"$sum": _missing_count_sum()},
            "recordCount": {"$sum": 1},
            "maxSalary": {"$max": "$salary"},
            "sources": {"$addToSet": "$source"},
            "pages": {"$addToSet": "$page"},
        }},
        {"$sort": {"studentsPlaced": -1, "_id": 1}},
    ]
    return list(coll.aggregate(pipeline))


def query_top_recruiter_per_year(db, year: int) -> list:
    coll = db[RECORDS_COLLECTION]
    pipeline = [
        {"$match": {
            "year": year,
            "isInternship": {"$ne": True},
            "studentsPlaced": {"$type": "number"},
        }},
        {"$group": {
            "_id": "$company",
            "total": {"$sum": "$studentsPlaced"},
            "sources": {"$addToSet": "$source"},
            "pages": {"$addToSet": "$page"},
        }},
        {"$sort": {"total": -1}},
        {"$limit": 10},
    ]
    return list(coll.aggregate(pipeline))


def query_highest_package(db, year: int = None) -> list:
    coll = db[RECORDS_COLLECTION]
    match = {"salary": {"$type": "number"}, "isInternship": {"$ne": True}}
    if year:
        match["year"] = year
    pipeline = [
        {"$match": match},
        {"$sort": {"salary": -1}},
        {"$group": {
            "_id": "$year",
            "maxSalary": {"$first": "$salary"},
            "company": {"$first": "$company"},
            "source": {"$first": "$source"},
            "page": {"$first": "$page"},
        }},
        {"$sort": {"_id": 1}},
    ]
    return list(coll.aggregate(pipeline))


def query_lowest_package(db, year: int = None) -> list:
    coll = db[RECORDS_COLLECTION]
    match = {"salary": {"$gt": 0}, "isInternship": {"$ne": True}}
    if year:
        match["year"] = year
    pipeline = [
        {"$match": match},
        {"$sort": {"salary": 1}},
        {"$group": {
            "_id": "$year",
            "minSalary": {"$first": "$salary"},
            "company": {"$first": "$company"},
            "source": {"$first": "$source"},
            "page": {"$first": "$page"},
        }},
        {"$sort": {"_id": 1}},
    ]
    return list(coll.aggregate(pipeline))


def query_companies_above_package(db, min_salary_lpa: float, year: int = None) -> list:
    coll = db[RECORDS_COLLECTION]
    match = {
        "salary": {"$gte": min_salary_lpa * 100_000},
        "isInternship": {"$ne": True},
    }
    if year:
        match["year"] = year
    pipeline = [
        {"$match": match},
        {"$group": {
            "_id": {"company": "$company", "year": "$year"},
            "salary": {"$max": "$salary"},
            "studentsPlaced": {"$sum": _valid_count_sum()},
            "recordsMissingStudentCount": {"$sum": _missing_count_sum()},
            "sources": {"$addToSet": "$source"},
            "pages": {"$addToSet": "$page"},
        }},
        {"$project": {
            "company": "$_id.company",
            "year": "$_id.year",
            "salary": 1,
            "studentsPlaced": 1,
            "recordsMissingStudentCount": 1,
            "sources": 1,
            "pages": 1,
        }},
        {"$sort": {"year": 1, "salary": -1}},
    ]
    return list(coll.aggregate(pipeline))


def query_companies_every_year(db) -> list:
    coll = db[RECORDS_COLLECTION]
    pipeline = [
        {"$match": {"isInternship": {"$ne": True}, "year": {"$in": EXPECTED_YEARS}}},
        {"$group": {
            "_id": "$company",
            "years": {"$addToSet": "$year"},
            "sources": {"$addToSet": "$source"},
            "pages": {"$addToSet": "$page"},
        }},
        {"$project": {
            "company": "$_id",
            "yearsCount": {"$size": "$years"},
            "years": 1,
            "sources": 1,
            "pages": 1,
        }},
        {"$match": {"yearsCount": {"$gte": len(EXPECTED_YEARS)}}},
        {"$sort": {"company": 1}},
    ]
    return list(coll.aggregate(pipeline))


def query_internships(db) -> list:
    coll = db[RECORDS_COLLECTION]
    pipeline = [
        {"$match": {"internshipStipend": {"$type": "number"}}},
        {"$group": {
            "_id": {"company": "$company", "year": "$year"},
            "stipend": {"$max": "$internshipStipend"},
            "source": {"$first": "$source"},
            "page": {"$first": "$page"},
        }},
        {"$project": {
            "company": "$_id.company",
            "year": "$_id.year",
            "stipend": 1,
            "source": 1,
            "page": 1,
        }},
        {"$sort": {"year": 1, "company": 1}},
    ]
    return list(coll.aggregate(pipeline))


def query_highest_packages_all_years(db, years: list = None) -> list:
    coll = db[RECORDS_COLLECTION]
    match = {"salary": {"$type": "number"}, "isInternship": {"$ne": True}}
    if years:
        match["year"] = {"$in": years}
    pipeline = [
        {"$match": match},
        {"$sort": {"salary": -1}},
        {"$group": {
            "_id": "$year",
            "maxSalary": {"$first": "$salary"},
            "topCompany": {"$first": "$company"},
            "source": {"$first": "$source"},
            "page": {"$first": "$page"},
        }},
        {"$sort": {"_id": 1}},
    ]
    return list(coll.aggregate(pipeline))


def query_lowest_packages_all_years(db, years: list = None) -> list:
    coll = db[RECORDS_COLLECTION]
    match = {"salary": {"$gt": 0}, "isInternship": {"$ne": True}}
    if years:
        match["year"] = {"$in": years}
    pipeline = [
        {"$match": match},
        {"$sort": {"salary": 1}},
        {"$group": {
            "_id": "$year",
            "minSalary": {"$first": "$salary"},
            "company": {"$first": "$company"},
            "source": {"$first": "$source"},
            "page": {"$first": "$page"},
        }},
        {"$sort": {"_id": 1}},
    ]
    return list(coll.aggregate(pipeline))


# ---------------------------------------------------------------------------
# Atlas Vector Search status and semantic retrieval
# ---------------------------------------------------------------------------
def vector_index_status(db) -> dict:
    """Inspect the existing Atlas index without creating or changing indexes."""
    base = {
        "name": VECTOR_INDEX_NAME,
        "ready": False,
        "status": "unknown",
        "dimensions": None,
        "similarity": None,
        "fields": {"embedding": False, "year": False, "company": False},
    }
    try:
        indexes = list(db[DOCUMENTS_COLLECTION].list_search_indexes())
        index = next((item for item in indexes if item.get("name") == VECTOR_INDEX_NAME), None)
        if not index:
            return {**base, "status": "missing", "message": "Atlas Vector Search index was not found."}

        definition = index.get("latestDefinition") or index.get("definition") or {}
        fields = definition.get("fields", [])
        vector_field = next(
            (field for field in fields
             if field.get("type") == "vector" and field.get("path") == "embedding"),
            None,
        )
        filter_paths = {
            field.get("path") for field in fields if field.get("type") == "filter"
        }
        state = str(index.get("status", "unknown")).upper()
        dimensions = vector_field.get("numDimensions") if vector_field else None
        similarity = vector_field.get("similarity") if vector_field else None
        dimension_ok = dimensions == EMBEDDING_DIMENSIONS
        similarity_ok = str(similarity).lower() == "cosine"
        filters_ok = "year" in filter_paths and "company" in filter_paths
        ready = state == "READY" and bool(index.get("queryable"))
        configured = ready and dimension_ok and similarity_ok and filters_ok
        status = "ready" if configured else (
            "building" if state in {"BUILDING", "PENDING"} else "misconfigured"
        )
        return {
            **base,
            "ready": configured,
            "status": status,
            "dimensions": dimensions,
            "similarity": similarity,
            "fields": {
                "embedding": bool(vector_field),
                "year": "year" in filter_paths,
                "company": "company" in filter_paths,
            },
            "message": None if configured else (
                "Index must be READY and queryable, with a 384-dimensional cosine vector on `embedding` "
                "and `year` and `company` filter fields."
            ),
        }
    except Exception as exc:
        logger.warning("Could not inspect Atlas Vector Search index [%s]", type(exc).__name__)
        return {**base, "status": "unavailable", "message": "Atlas index status could not be read."}


def vector_search(db, query: str, year_filter=None, limit: int = 5) -> list:
    """Search placement_documents semantically using the existing Atlas index."""
    coll = db[DOCUMENTS_COLLECTION]
    limit = max(1, min(int(limit), 20))
    query_embedding = embed_query(query)
    search = {
        "index": VECTOR_INDEX_NAME,
        "path": "embedding",
        "queryVector": query_embedding,
        "numCandidates": max(100, limit * 20),
        "limit": limit,
    }
    if isinstance(year_filter, int):
        search["filter"] = {"year": {"$eq": year_filter}}
    elif year_filter:
        search["filter"] = {"year": {"$in": list(year_filter)}}
    pipeline = [
        {"$vectorSearch": search},
        {"$project": {
            "text": 1,
            "company": 1,
            "year": 1,
            "source": 1,
            "page": 1,
            "score": {"$meta": "vectorSearchScore"},
        }},
    ]
    try:
        return list(coll.aggregate(pipeline))
    except Exception as exc:
        logger.warning("Atlas Vector Search unavailable [%s]", type(exc).__name__)
        return []


# ---------------------------------------------------------------------------
# Hybrid RAG routing
# ---------------------------------------------------------------------------
def hybrid_retrieve(db, question: str) -> dict:
    """Route exact numerical questions to aggregations and retrieve PDF context."""
    records = db[RECORDS_COLLECTION]
    try:
        available_companies = records.distinct("company")
    except Exception:
        available_companies = []
    intent = detect_intent(question, available_companies)
    company = intent["company_mentioned"]
    years = intent["years_mentioned"]
    lowered = question.lower()
    structured_data = {}

    if company:
        structured_data["company_yearly"] = query_company_yearly(db, company, years or None)

    if intent["is_company_breakdown"]:
        structured_data["company_statistics"] = query_company_statistics(
            db, years[0] if years else None
        )

    if (
        (intent["is_total_query"] and not company and not intent["is_company_breakdown"])
        or (intent["is_comparison"] and years and not company)
    ):
        structured_data["total_per_year"] = query_total_placements_per_year(db, years or None)

    package_question = bool(re.search(r"\b(package|salary|ctc|lpa|compensation)\b", lowered))
    if intent["is_top_query"] and package_question:
        structured_data["highest_packages"] = (
            query_highest_package(db, years[0]) if len(years) == 1
            else query_highest_packages_all_years(db, years or None)
        )
    if intent["is_lowest_query"] and package_question:
        structured_data["lowest_packages"] = (
            query_lowest_package(db, years[0]) if len(years) == 1
            else query_lowest_packages_all_years(db, years or None)
        )

    recruiter_question = bool(re.search(r"\b(recruit|hire|hiring|placed|selection)\w*\b", lowered))
    if intent["is_top_query"] and recruiter_question and not package_question:
        recruiter_years = years
        if not recruiter_years:
            try:
                recruiter_years = sorted(y for y in records.distinct("year") if isinstance(y, int))[-1:]
            except Exception:
                recruiter_years = []
        for year in recruiter_years:
            structured_data[f"top_recruiter_{year}"] = query_top_recruiter_per_year(db, year)

    if intent["is_internship"]:
        structured_data["internships"] = query_internships(db)

    if re.search(r"\b(every year|all years|each year)\b", lowered) and not company:
        structured_data["companies_every_year"] = query_companies_every_year(db)

    threshold = re.search(
        r"\babove\s+(\d+(?:\.\d+)?)\s*(?:lpa|lakhs?|crore)?", lowered
    )
    if threshold:
        amount = float(threshold.group(1))
        if "crore" in lowered:
            amount *= 100
        structured_data["companies_above_package"] = query_companies_above_package(
            db, amount, years[0] if len(years) == 1 else None
        )

    needs_pdf_context = not structured_data or bool(
        re.search(r"\b(details?|role|responsibilit\w*|describe|explain|context|according to the pdf)\b", lowered)
    )
    semantic_docs = (
        vector_search(db, question, year_filter=years or None) if needs_pdf_context else []
    )
    return {
        "structured_data": structured_data,
        "semantic_docs": semantic_docs,
        "intent": intent,
    }
