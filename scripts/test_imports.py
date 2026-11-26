"""Report availability of the application's local-only Python dependencies."""

from importlib.util import find_spec

modules = {
    "fastapi": "fastapi",
    "pymongo": "pymongo",
    "pdfplumber": "pdfplumber",
    "langchain_ollama": "langchain_ollama",
    "langchain_huggingface": "langchain_huggingface",
    "langchain_community": "langchain_community",
    "langchain_mongodb": "langchain_mongodb",
    "sentence_transformers": "sentence_transformers",
}
missing = []
for label, module in modules.items():
    installed = find_spec(module) is not None
    print(f"{'OK' if installed else 'MISSING'}: {label}")
    if not installed:
        missing.append(label)
if missing:
    raise SystemExit(1)
