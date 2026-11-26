"""Legacy diagnostic filename retained for checking local Ollama readiness."""

import json
import os
import urllib.request

from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
model_name = os.getenv("MODEL_NAME", "llama3.2")

try:
    with urllib.request.urlopen(f"{base_url}/api/tags", timeout=4) as response:
        models = json.loads(response.read().decode("utf-8")).get("models", [])
    installed = any(
        item.get("name") == model_name or item.get("name", "").startswith(f"{model_name}:")
        for item in models
    )
    print(f"Ollama available: yes; {model_name} installed: {'yes' if installed else 'no'}")
except Exception as exc:
    print(f"Ollama readiness check failed [{type(exc).__name__}].")
