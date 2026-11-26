import os
import re
from collections.abc import Mapping

import certifi
from dotenv import load_dotenv
from pymongo import MongoClient


def safe_error_value(value):
    """Redact connection strings and credential-like fields before printing errors."""
    if isinstance(value, Mapping):
        safe = {}
        for key, item in value.items():
            key_text = str(key)
            if re.search(r"password|passwd|username|api.?key|token|secret|connection.?string", key_text, re.I):
                safe[key_text] = "[REDACTED]"
            else:
                safe[key_text] = safe_error_value(item)
        return safe
    if isinstance(value, (list, tuple)):
        return [safe_error_value(item) for item in value]

    text = str(value)
    text = re.sub(r"mongodb(?:\+srv)?://[^\s\"'<>]+", "[MONGODB_URI_REDACTED]", text, flags=re.I)
    text = re.sub(r"AIza[0-9A-Za-z_-]{20,}", "[API_KEY_REDACTED]", text)
    text = re.sub(r"\b(?:sk-[A-Za-z0-9_-]{20,}|gsk_[A-Za-z0-9_-]{20,}|xai-[A-Za-z0-9_-]{20,})\b", "[API_KEY_REDACTED]", text)
    return text


load_dotenv()

uri = os.getenv("MONGO_URI")

if not uri:
    print("ERROR: MONGO_URI not found in .env")
    raise SystemExit(1)

print("MongoDB URI found.")

client = None
try:
    client = MongoClient(
        uri,
        tls=True,
        tlsCAFile=certifi.where(),
        serverSelectionTimeoutMS=15000,
    )

    client.admin.command("ping")

    print("SUCCESS: MongoDB Atlas Connected!")

except Exception as e:
    print("ERROR TYPE:", type(e).__name__)
    print("ERROR MESSAGE:", safe_error_value(str(e)))

    if hasattr(e, "code"):
        print("ERROR CODE:", e.code)

    if hasattr(e, "details"):
        print("ERROR DETAILS:", safe_error_value(e.details))

finally:
    if client is not None:
        client.close()
