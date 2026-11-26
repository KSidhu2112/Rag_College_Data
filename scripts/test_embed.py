"""Standalone local MiniLM embedding check."""

from langchain_huggingface import HuggingFaceEmbeddings

vector = HuggingFaceEmbeddings(
    model_name="sentence-transformers/all-MiniLM-L6-v2"
).embed_query("CVR College placement data")
print(f"Generated a {len(vector)}-dimension local embedding.")
assert len(vector) == 384
