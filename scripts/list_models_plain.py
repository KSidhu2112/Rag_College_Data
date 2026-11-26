"""Plain text list of models available from local Ollama."""

import json
import os
import urllib.request

from dotenv import load_dotenv

load_dotenv("backend/.env")
url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/") + "/api/tags"
try:
    with urllib.request.urlopen(url, timeout=4) as response:
        payload = json.loads(response.read().decode("utf-8"))
    for model in payload.get("models", []):
        print(model.get("name", "unknown"))
except Exception as exc:
    print(f"Ollama is unavailable [{type(exc).__name__}].")
