"""Minimal local Ollama reproduction helper; no cloud API or vector store."""

import os

from dotenv import load_dotenv
from langchain_ollama import ChatOllama

load_dotenv("backend/.env")
model = ChatOllama(
    model=os.getenv("MODEL_NAME", "llama3.2"),
    base_url=os.getenv("OLLAMA_BASE_URL", "http://localhost:11434"),
    temperature=0.2,
    client_kwargs={"timeout": 120},
)
print(model.invoke("What placement questions can this assistant answer?").content)
