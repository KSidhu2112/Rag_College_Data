"""Verify the configured local Ollama chat model."""

import os

from dotenv import load_dotenv
from langchain_ollama import ChatOllama

load_dotenv("backend/.env")
model_name = os.getenv("MODEL_NAME", "llama3.2")
base_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

try:
    response = ChatOllama(
        model=model_name,
        base_url=base_url,
        temperature=0.2,
        client_kwargs={"timeout": 120},
    ).invoke("Reply with the single word ready.")
    print(f"Ollama model {model_name} responded successfully.")
    print(response.content)
except Exception as exc:
    print(f"Ollama check failed [{type(exc).__name__}]. Start Ollama and confirm the model is installed.")
