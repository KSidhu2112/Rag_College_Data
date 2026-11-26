"""Verify the local 384-dimensional MiniLM embedding configuration."""

import os

from dotenv import load_dotenv
from langchain_huggingface import HuggingFaceEmbeddings

load_dotenv("backend/.env")
model_name = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

try:
    vector = HuggingFaceEmbeddings(model_name=model_name).embed_query("CVR placement report")
    print(f"Embedding model: {model_name}")
    print(f"Vector dimensions: {len(vector)}")
    if len(vector) != 384:
        raise ValueError("MiniLM vector size must be 384")
except Exception as exc:
    print(f"Embedding check failed [{type(exc).__name__}].")
    raise
