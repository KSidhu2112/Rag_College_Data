import os
import traceback
from dotenv import load_dotenv
from langchain_community.vectorstores import FAISS
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_ollama import ChatOllama
from langchain_classic.chains import ConversationalRetrievalChain
from langchain_classic.memory import ConversationBufferMemory
from langchain_core.prompts import PromptTemplate
from langchain_core.retrievers import BaseRetriever
from langchain_core.documents import Document
from typing import List

# Load environment variables
ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(os.path.dirname(ROOT_DIR), "backend", ".env"))

MODEL_NAME = os.getenv("MODEL_NAME", "llama3.2")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
FAISS_INDEX_PATH = os.path.join(os.path.dirname(ROOT_DIR), "backend", "faiss_index")

print(f"Testing with: LLM={MODEL_NAME}, Embedding={EMBEDDING_MODEL}")

try:
    embeddings = HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL)
    llm = ChatOllama(
        model=MODEL_NAME,
        base_url=OLLAMA_BASE_URL,
        temperature=0.2,
        client_kwargs={"timeout": 120},
    )

    print(f"Loading FAISS index from {FAISS_INDEX_PATH}...")
    vector_db = FAISS.load_local(
        FAISS_INDEX_PATH, 
        embeddings,
        allow_dangerous_deserialization=True
    )
    print("FAISS index loaded successfully.")
    
    memory = ConversationBufferMemory(
        memory_key="chat_history",
        return_messages=True,
        output_key="answer"
    )

    QA_PROMPT_TEMPLATE = """You are an intelligent AI assistant for a college chatbot.

You have access to retrieved context from a vector database (RAG), but you also have your own general knowledge.

Your job is to answer ALL user questions intelligently using the following rules:

1. If the question is related to the provided context:
   - Use ONLY the context to answer
   - Be accurate and specific
   - Do not hallucinate extra details

2. If the question is NOT related to the context:
   - Answer using your general knowledge like ChatGPT
   - Provide clear and helpful explanations

3. If the context is empty or irrelevant:
   - Ignore it and answer normally

4. Always:
   - Be conversational and clear
   - Do not say "based on context" or "according to document"
   - Do not mention RAG or retrieval process
   - Keep answers user-friendly

Context:
{context}

Question: {question}

Answer:"""

    QA_PROMPT = PromptTemplate(
        template=QA_PROMPT_TEMPLATE, 
        input_variables=["context", "question"]
    )

    # Fallback Logic: Custom Retriever that filters by score
    class ScoreThresholdRetriever(BaseRetriever):
        vectorstore: FAISS
        threshold: float = 1.5  # Distance threshold for FAISS
        k: int = 5

        def _get_relevant_documents(self, query: str) -> List[Document]:
            docs_and_scores = self.vectorstore.similarity_search_with_score(query, k=self.k)
            relevant_docs = [doc for doc, score in docs_and_scores if score < self.threshold]
            print(f"Retrieved {len(docs_and_scores)} total docs. {len(relevant_docs)} passed threshold {self.threshold}")
            return relevant_docs

    custom_retriever = ScoreThresholdRetriever(vectorstore=vector_db, threshold=1.5, k=5)

    rag_chain = ConversationalRetrievalChain.from_llm(
        llm=llm,
        retriever=custom_retriever,
        memory=memory,
        return_source_documents=True,
        combine_docs_chain_kwargs={"prompt": QA_PROMPT}
    )

    queries = ["placements", "What is a computer?", "Who is Einstein?"]
    for query in queries:
        print(f"\n--- Running query: '{query}' ---")
        response = rag_chain.invoke({"question": query})
        print("Answer:")
        print(response["answer"])
        print("Sources found:", len(response.get("source_documents", [])))

except Exception as e:
    print("Error occurred!")
    with open("rag_trace.txt", "w", encoding="utf-8") as f:
        f.write(traceback.format_exc())
    print("Trace written to rag_trace.txt")
