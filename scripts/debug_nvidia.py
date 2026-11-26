"""Legacy diagnostic filename; checks only the configured local Ollama service."""

import json
import os
import urllib.request

from dotenv import load_dotenv

load_dotenv("backend/.env")
base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
try:
    request = urllib.request.Request(f"{base_url}/api/tags")
    with urllib.request.urlopen(request, timeout=4) as response:
        models = json.loads(response.read().decode("utf-8")).get("models", [])
    print(f"Ollama is available at {base_url}.")
    print("Installed models:")
    for model in models:
        print(f"- {model.get('name', 'unknown')}")
except Exception as exc:
    print(f"Ollama could not be reached [{type(exc).__name__}].")
