#### The following lab code is for educational purposes only. Contact: architect@ajou.ac.kr, audit@korea.ac.kr Sungryel Lim Ph.D.

from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from sqlalchemy.ext.asyncio import create_async_engine
from fastapi.responses import JSONResponse
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.vectorstores import FAISS
from langchain_openai import ChatOpenAI
from langchain_openai import OpenAIEmbeddings
from pydantic import BaseModel, Field
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from pypdf import PdfReader
from langchain_core.messages import HumanMessage
from fastapi.middleware.cors import CORSMiddleware

# It is recommended to keep packages at the versions matching the author's updates
# Directly modifying the author's site-packages/<package-name>/ is not recommended
# It will be reverted on a later pip install -U and may cause version conflicts (e.g. langchain.text_splitter)
# For reference, the following is a list of deprecated or unused packages
# from langchain_community.embeddings import HuggingFaceEmbeddings
# from langchain.vectorstores import FAISS
# from langchain.chat_models import ChatOpenAI
# from langchain.embeddings import OpenAIEmbeddings
# from langchain_openai import OpenAIEmbeddings, ChatOpenAI
# from langchain_community.embeddings import OpenAIEmbeddings
# from langchain.chat_models import ChatOpenAI
# from langchain.schema import HumanMessage
# from langchain.embeddings import HuggingFaceEmbeddings
# from pydantic import BaseModel

from typing import List, Dict, Any, Optional
import os
import re
import json
import asyncio
import tempfile
from datetime import datetime, UTC
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import os
from pathlib import Path
from dotenv import load_dotenv

# Load the .env file located in the same directory as this Python file
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")

if not OPENAI_API_KEY:
    raise RuntimeError("OPENAI_API_KEY is not set.")

# ✅ DB connection info
ASYNC_DB_URL = os.getenv("ASYNC_DB_URL", "mysql+aiomysql://root:password@127.0.0.1:53301/sql_db?charset=utf8mb4")
engine = create_async_engine(ASYNC_DB_URL)

# ✅ FastAPI instance
app = FastAPI(
    title="RAG-based Closed Source LLM API Server",
    description="Vectorization of external information + LLM question answering",
    version="1.0.0"
)

# Allow lab front-end origins without pinning an IP. (HTTP, IPv4/hostname of the same server)
# Additional origins can be added as a comma-separated list in the RAG_ALLOWED_ORIGINS environment variable.
# In production, restrict this to explicitly allow only public domains.
RAG_ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv("RAG_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]
RAG_FRONTEND_PORTS = [
    p.strip() for p in os.getenv("RAG_FRONTEND_PORTS", "8008,5174,5173").split(",")
    if p.strip().isdigit()
]
# For development/on-campus labs: allow only hostnames or IPv4 addresses on the specified front-end ports
RAG_ORIGIN_REGEX = (
    r"^http://(?:localhost|127\.0\.0\.1|"
    r"(?:[A-Za-z0-9-]+\.)*[A-Za-z0-9-]+|"
    r"(?:\d{1,3}\.){3}\d{1,3})"
    + r":(?:" + "|".join(RAG_FRONTEND_PORTS or ["8008"]) + r")$"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=RAG_ALLOWED_ORIGINS,
    allow_origin_regex=RAG_ORIGIN_REGEX,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
    allow_credentials=False,
)

# ✅ Global vector stores
VECTORSTORE_WEB = None
VECTORSTORE_PDF = None

# Vector store global variables
VECTORSTORE_WEB = None
VECTORSTORE_PDF = None

# ✅ External (web search, OpenAI only)
web_path = "faiss_db/web"
if os.path.exists(f"{web_path}/index.faiss") and os.path.exists(f"{web_path}/index.pkl"):
    VECTORSTORE_WEB = FAISS.load_local(
        web_path,
        embeddings=OpenAIEmbeddings(),
        allow_dangerous_deserialization=True
    )
    print("✅ VECTORSTORE_WEB loaded")
else:
    print("❌ No vectorized files found for VECTORSTORE_WEB.")

# ✅ PDF (for uploads, OpenAI only)
pdf_path = "faiss_db/pdf"
if os.path.exists(f"{pdf_path}/index.faiss") and os.path.exists(f"{pdf_path}/index.pkl"):
    VECTORSTORE_PDF = FAISS.load_local(
        pdf_path,
        embeddings=OpenAIEmbeddings(),  # ← typo fixed
        allow_dangerous_deserialization=True
    )
    print("✅ VECTORSTORE_PDF loaded")
else:
    print("❌ No vectorized files found for VECTORSTORE_PDF.")

# ✅ Extract PDF text
def load_paper(file_path: str) -> str:
    reader = PdfReader(file_path)
    return "\n".join(text for page in reader.pages if (text := page.extract_text()))

# ✅ Web search → vectorize external information
@app.post("/upload-topic", summary="Web search → vectorize external information", tags=["External Information"])
async def upload_topic(topic: str = Query(..., description="Topic to search for")):
    try:
        import os, re, aiohttp
        from langchain_text_splitters import RecursiveCharacterTextSplitter
        from langchain_community.vectorstores import FAISS
        from langchain_openai import OpenAIEmbeddings

        # ---- 1) Naver News search: pass headers/params + pagination ----
        NAVER_CLIENT_ID = os.getenv("NAVER_CLIENT_ID", "")
        NAVER_CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET", "")

        search_url = "https://openapi.naver.com/v1/search/news.json"
        headers = {
            "X-Naver-Client-Id": NAVER_CLIENT_ID,
            "X-Naver-Client-Secret": NAVER_CLIENT_SECRET,
        }

        want = 20          # Target number of items to collect
        display = 20       # Items per request (up to 100; consider cost/policy)
        start = 1
        items = []

        async with aiohttp.ClientSession() as session:
            while len(items) < want:
                params = {
                    "query": topic,
                    "display": display,
                    "start": start,     # 1, 21, 41 … (increments by display)
                    "sort": "date",
                }
                async with session.get(search_url, headers=headers, params=params) as resp:
                    # Check status code (detect 401/429 etc. early)
                    resp.raise_for_status()
                    data = await resp.json()

                batch = data.get("items", [])
                if not batch:
                    break

                # Naver includes <b>…</b> tags → remove them
                def strip_tags(s: str) -> str:
                    return re.sub(r"</?b>", "", s or "")

                for it in batch:
                    it["title"] = strip_tags(it.get("title", ""))
                    it["description"] = strip_tags(it.get("description", ""))
                items.extend(batch)

                start += display
                if start > 1000:  # Guard against the API limit
                    break

        if not items:
            return {"message": "No search results found.", "collected": 0}

        # ---- 2) Build text (mainly title + summary) ----
        texts = [
            f"title: {it.get('title','')}\nlink: {it.get('link','')}\ndesc: {it.get('description','')}"
            for it in items
        ]
        # Truncate overly long text to stabilize embedding
        texts = [t[:3000] for t in texts]

        # ---- 3) Split text ----
        splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=80)
        docs = splitter.create_documents(texts)

        if not docs:
            return {"message": "No documents to vectorize.", "collected": len(items)}

        # ---- 4) Vectorize ----
        global VECTORSTORE_WEB
        VECTORSTORE_WEB = FAISS.from_documents(docs, OpenAIEmbeddings())

        # ---- 5) Save to disk ----
        save_path = "faiss_db/web"
        os.makedirs(save_path, exist_ok=True)
        VECTORSTORE_WEB.save_local(save_path)

        return {
            "message": f"Vectorized and saved {len(docs)} web document chunks",
            "collected": len(items),
            "sample_titles": [it.get("title", "") for it in items[:3]],
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ✅ PDF upload and vectorization
@app.post("/upload-paper", summary="PDF upload and vectorization", tags=["PDF Processing"])
async def upload_pdf(file: UploadFile = File(...)):
    if not file.filename.endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are allowed.")

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as tmp:
            tmp.write(await file.read())
            tmp_path = tmp.name

        try:
            paper_text = load_paper(tmp_path)
        finally:
            os.unlink(tmp_path)
        if not paper_text.strip():
            raise HTTPException(status_code=422, detail="Could not extract text from the PDF. If it is a scanned PDF, OCR is required.")
        splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=100)
        docs = splitter.create_documents([paper_text], metadatas=[{"source": file.filename}])

        global VECTORSTORE_PDF
        VECTORSTORE_PDF = FAISS.from_documents(docs, OpenAIEmbeddings())

        # ✅ Save to disk
        os.makedirs("faiss_db/pdf", exist_ok=True)
        VECTORSTORE_PDF.save_local("faiss_db/pdf")

        return JSONResponse(content={
            "message": f"Vectorized and saved {len(docs)} PDF chunks",
            "extracted_characters": len(paper_text),
            "preview": paper_text[:300]
        })
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# Query request/response model definitions
# ✅ Query request model
class RAGRequest(BaseModel):
    prompt: str = Field(default=..., description="Question prompt")
    source: str = Field(default=..., description="web | pdf")
    top_k: int = Field(default=5, ge=1, description="Number of results to retrieve (default 5)")

    class Config:
        validate_by_name = True

# ✅ Response model (Field can be omitted if only descriptions are needed)
class AnswerResponse(BaseModel):
    prompt: str
    response: str

# ✅ RAG-based question answering
from fastapi import Body

# Utilities
def extract_by_marker(text: str,
                      start: str = "### ANSWER_START",
                      end: str = "### ANSWER_END") -> str | None:
    i = text.find(start)
    if i == -1:
        return None
    j = text.find(end, i + len(start))
    if j == -1:
        return None
    return text[i + len(start): j].strip()

# Simple fallback parser for when the context has the form "id:\n title:\n content:" (optional)
import re
def fallback_extract_from_context(context: str, question: str) -> str | None:
    q = re.sub(r"[^\w가-힣A-Za-z0-9 ]", "", question).strip()
        # []: character class (matches any one character inside it)
        # ^: at the start of a character class it means "not" → characters NOT included in it
        # \w: letters + digits + underscore → same as [A-Za-z0-9_]
        # 가-힣: Unicode range of precomposed Korean (Hangul) syllables
        # A-Za-z0-9: English letters and digits (redundant, but stated explicitly)
        # Space ( ): allows spaces
    blocks = re.split(r"\n\s*\n", context.strip())
    for b in blocks:
        m_title = re.search(r"^title:\s*(.+)$", b, flags=re.MULTILINE | re.IGNORECASE)
        m_content = re.search(r"^content:\s*(.+)$", b, flags=re.MULTILINE | re.IGNORECASE)
                    # ^content:
                    # → the line must start with content:
                    # (^, meaning start of line, applies to each line when re.MULTILINE is set)
                    # \s*
                    # → allows zero or more spaces after content:
                    # (.+)
                    # → at least one character of content must follow
                    # → this part is extracted as capture group 1
                    # $
                    # → matches up to the end of the line
        if m_title and m_content:
            t = re.sub(r"[^\w가-힣A-Za-z0-9 ]", "", m_title.group(1)).strip()
            if q.lower() in t.lower():
                return m_content.group(1).strip()
    m_any = re.search(r"^content:\s*(.+)$", context, flags=re.MULTILINE | re.IGNORECASE)
    return m_any.group(1).strip() if m_any else None

# ✅ Question answering router
@app.post("/rag-query", response_model=AnswerResponse, summary="Closed Source LLM + vector DB query", tags=["Question Answering"])
async def rag_query(rag_request: RAGRequest = Body(...)):
    # 1. Choose the vector store and LLM
    if rag_request.source == "web":
        if VECTORSTORE_WEB is None:
            raise HTTPException(
                status_code=400,
                detail="❗ External WEB vectors are not loaded. Please collect external information and vectorize it first.",
            )
        vectorstore = VECTORSTORE_WEB
        llm = ChatOpenAI(model="gpt-4o", temperature=0.3)
        llm_type = "openai" # huggingface

    elif rag_request.source == "pdf":
        if VECTORSTORE_PDF is None:
            raise HTTPException(
                status_code=400,
                detail="❗ PDF vectors are not loaded. Please vectorize a PDF file first.",
            )
        vectorstore = VECTORSTORE_PDF
        llm = ChatOpenAI(model="gpt-4o", temperature=0.3)
        llm_type = "openai"

    else:
        raise HTTPException(
            status_code=400,
            detail="❗ source must be either 'web' or 'pdf'.",
        )

    # 2. Retrieve and generate the LLM response
    try:
        source = rag_request.source
        top_k = max(5, (rag_request.top_k or 5))

        # -------------------- PDF: check search results + robust response handling --------------------
        if source == "pdf":
            docs_scores = vectorstore.similarity_search_with_score(rag_request.prompt, k=top_k)
            print(f"[PDF search] question={rag_request.prompt!r}, documents found={len(docs_scores)}")
            for i, (doc, score) in enumerate(docs_scores, start=1):
                print(f"[PDF search {i}] distance={score:.5f}, content={doc.page_content[:300]!r}")

            if not docs_scores:
                return AnswerResponse(prompt=rag_request.prompt, response="No search results found in the PDF knowledge base.")

            # Removed the arbitrary distance threshold and use the top search results instead.
            # The previous logic, with a 0.12 margin, could exclude too many documents.
            MAX_CONTEXT_CHARS = 12000
            chunks, total = [], 0
            for i, (doc, _) in enumerate(docs_scores, start=1):
                content = (doc.page_content or "").strip()
                if not content:
                    continue
                remaining = MAX_CONTEXT_CHARS - total
                if remaining <= 0:
                    break
                excerpt = content[:remaining]
                chunks.append(f"[Document {i}]\n{excerpt}")
                total += len(excerpt)
            context = "\n\n".join(chunks)
            if not context.strip():
                return AnswerResponse(prompt=rag_request.prompt, response="The text retrieved from the PDF is empty.")

            full_prompt = (
                "Below is content retrieved from the uploaded PDF. Answer in Simplified Chinese based on the PDF content. "
                "If the question is a single word or a topic name, explain that topic based on the PDF. "
                "Do not make up facts that are not in the PDF. If there is truly no supporting evidence, answer 'N/A'.\n\n"
                f"PDF search results:\n{context}\n\n"
                f"Question: {rag_request.prompt}\n\n"
                "Answer:"
            )
            raw = llm.invoke([HumanMessage(content=full_prompt)]).content
            raw = raw.strip() if isinstance(raw, str) else str(raw).strip()
            print(f"[PDF LLM raw response] {raw[:1500]}")
            # Use the raw LLM output as the answer even if the markers are missing.
            final = (extract_by_marker(raw) or raw).strip()
            if not final or final.upper() == "N/A":
                final = "Could not find an answer in the PDF knowledge base. Please try a more specific question."
            return AnswerResponse(prompt=rag_request.prompt, response=final)

        # -------------------- WEB search --------------------
        elif source == "web":
            q = rag_request.prompt or ""
            # Simple check for whether the query contains Korean
            has_korean = any('\uac00' <= ch <= '\ud7a3' for ch in q)
            merged = []

            def limited_context(docs, limit_chars=4000):
                buf, total = [], 0
                for d in docs:
                    pc = getattr(d, "page_content", "") or ""
                    if not pc.strip():
                        continue
                    if total + len(pc) > limit_chars:
                        break
                    buf.append(pc); total += len(pc)
                return "\n\n".join(buf)

            # 1st pass: original query
            docs1 = vectorstore.similarity_search(q, k=top_k)
            merged.extend(docs1)

            # 2nd pass: Korean → English translated query (a translation API is recommended in production)
            q_en = q
            try:
                if has_korean:
                    q_en = q  # TODO: apply actual translation
                    docs2 = vectorstore.similarity_search(q_en, k=top_k)
                    merged.extend(docs2)
            except Exception:
                pass  # Ignore translation/search failures

            # Deduplicate (simply by page_content)
            seen, merged_uniq = set(), []
            for d in merged:
                key = getattr(d, "page_content", "")
                if key and key not in seen:
                    seen.add(key); merged_uniq.append(d)

            if not merged_uniq:
                return AnswerResponse(prompt=rag_request.prompt,
                                    response="Not enough results were found in the web-search knowledge base. Please try again with different keywords.")

            context = limited_context(merged_uniq, limit_chars=4000)
            if not context.strip():
                return AnswerResponse(prompt=rag_request.prompt,
                                    response="Not enough results were found in the web-search knowledge base. Please try again with different keywords.")

            # Citation prompting and forced N/A are not used
            full_prompt = (
                "Write the answer using only the context below. Do not guess anything that is not in the context. "
                "If possible, append a brief source note in parentheses at the end of sentences (e.g. (Source 1), (Source 2)).\n"
                f"{context}\n\n"
                f"Question: {rag_request.prompt}\n\n"
                "### ANSWER_START\n"
                "<Answer (concise Simplified Chinese, with brief source notes if needed)>\n"
                "### ANSWER_END"
            )

            if llm_type == "huggingface": # Recommended when bge_embedder was used for embedding
                out = text_generator(full_prompt, max_new_tokens=200, do_sample=False, return_full_text=False) #  removed temperature=0.0
                raw = (out[0].get("generated_text") or "").strip()
                answer = extract_by_marker(raw)
                if not answer and 0 < len(raw) <= 500 and '###' not in raw:
                    answer = raw
            else:
                raw = llm.invoke([HumanMessage(content=full_prompt)]).content.strip()
                answer = extract_by_marker(raw) or raw

            final = (answer or "").strip()
            if final == "":
                final = "Not enough results were found in the web-search knowledge base. Please try again with different keywords."
            return AnswerResponse(prompt=rag_request.prompt, response=final)

        # -------------------- Other --------------------
        else:
            return AnswerResponse(prompt=rag_request.prompt, response="Unsupported source.")

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# Example run command:
# python -m uvicorn rag_external-web_pdf_closed_llm:app --port 8001 --reload
# Example for remote lab runs (from the project root):
# python -m uvicorn rag_external-web_pdf_closed_llm:app --host 0.0.0.0 --port 8001