"""Inspect the retained general-college FAISS index with its local MiniLM embedder."""

import os

from dotenv import load_dotenv
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings

load_dotenv("backend/.env")
index_path = "backend/faiss_index"
model_name = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

if not os.path.exists(index_path):
    raise SystemExit(f"FAISS index not found at {index_path}")

store = FAISS.load_local(
    index_path,
    HuggingFaceEmbeddings(model_name=model_name),
    allow_dangerous_deserialization=True,
)
print(f"FAISS index loaded with {store.index.ntotal} vectors.")
