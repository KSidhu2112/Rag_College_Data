"""Read-only, credential-safe MongoDB status helper for local diagnostics."""

import os
from pathlib import Path

import certifi
from dotenv import load_dotenv
from pymongo import MongoClient

from placement_rag import vector_index_status

load_dotenv(Path(__file__).with_name(".env"))


def safe_mongo_status() -> dict:
    uri = os.getenv("MONGO_URI")
    if not uri:
        return {"configured": False, "connected": False}

    database_name = os.getenv("DB_NAME", "learnhub_db")
    client = MongoClient(
        uri,
        tls=True,
        tlsCAFile=certifi.where(),
        serverSelectionTimeoutMS=5_000,
        connectTimeoutMS=5_000,
        appName="CVRPlacementDiagnostics",
    )
    try:
        client.admin.command("ping")
        db = client[database_name]
        collections = {
            name: db[name].count_documents({})
            for name in ("placement_records", "placement_documents", "chat_history")
        }
        years = sorted(year for year in db["placement_records"].distinct("year") if isinstance(year, int))
        return {
            "configured": True,
            "connected": True,
            "database": database_name,
            "collections": collections,
            "available_years": years,
            "vector_search": vector_index_status(db),
        }
    except Exception as exc:
        return {"configured": True, "connected": False, "error_type": type(exc).__name__}
    finally:
        client.close()


def print_mongo_status() -> None:
    """Print only non-secret connectivity and collection metadata."""
    print(safe_mongo_status())
