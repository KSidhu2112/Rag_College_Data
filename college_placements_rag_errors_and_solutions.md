# CVR College Placement RAG System — Errors & Solutions Report

**Date:** 05-Nov-2026  
**Project:** CVR College Placement Intelligence System (AI_RAG)  
**Backend:** FastAPI + MongoDB Atlas + LangChain + Sentence Transformers  
**Frontend:** React (Vite) + Axios  

---

## Summary of All Errors Found

| #  | Error                                        | Endpoint                        | HTTP Code | Root Cause                     | Status       |
|----|----------------------------------------------|---------------------------------|-----------|--------------------------------|--------------|
| 1  | MongoDB Authentication Failed                | All `/placement/*` endpoints    | 500       | Wrong credentials / Atlas config | **CRITICAL** |
| 2  | GET `/placement/stats` → 500                 | Dashboard stats loading         | 500       | MongoDB auth failure            | Caused by #1 |
| 3  | POST `/placement/chat` → 500                 | Chat query                      | 500       | MongoDB auth failure            | Caused by #1 |
| 4  | GET `/placement/db-status` → stale "Connected"| Sidebar DB status display       | 200       | Cached client object            | Misleading   |
| 5  | `UnicodeEncodeError` in console output       | Backend terminal logging        | N/A       | Windows cp1252 encoding for ✅❌ | Minor        |

---

## ERROR 1: MongoDB Authentication Failed (ROOT CAUSE)

### Error Message
```
bad auth : authentication failed, full error: {'ok': 0, 'errmsg': 'bad auth : authentication failed', 'code': 8000, 'codeName': 'AtlasError'}
```

### Where It Appears
- Chat bot response area (displayed to user)
- Browser developer console (Network tab → 500 responses)
- Backend terminal logs

### Root Cause Analysis
The MongoDB Atlas cluster **`cluster0.eorvcka.mongodb.net`** is reachable (DNS resolves to 3 SRV records), but the **username/password combination is being rejected** by Atlas.

**DNS Resolution:** ✅ Working
```
SRV Record: ac-yph9l0z-shard-00-00.eorvcka.mongodb.net.:27017
SRV Record: ac-yph9l0z-shard-00-01.eorvcka.mongodb.net.:27017
SRV Record: ac-yph9l0z-shard-00-02.eorvcka.mongodb.net.:27017
```

**Authentication:** ❌ Failed with all combinations:
- `[MONGODB URI REDACTED]`
- Same URI with `?authSource=admin`
- Same URI with `/learnhub_db` database

### Solution — Step by Step

#### Step A: Verify Database User in MongoDB Atlas
1. Go to **MongoDB Atlas Dashboard** → https://cloud.mongodb.com
2. Click your project → Click **Database Access** (left sidebar)
3. Find user **`ksidhusidhu2112_db_user`**
4. If user does NOT exist:
   - Click **"+ ADD NEW DATABASE USER"**
   - Authentication Method: **Password**
   - Username: `ksidhusidhu2112_db_user`
   - Password: `Rfx5QcZbaU02coV1`
   - Database User Privileges: **Atlas admin** (or "Read and write to any database")
   - Click **Add User**
5. If user EXISTS but password is wrong:
   - Click **Edit** (pencil icon) next to the user
   - Click **"Edit Password"**
   - Enter: `Rfx5QcZbaU02coV1`
   - Click **Update User**

#### Step B: Verify Network Access (IP Whitelist)
1. Go to **Network Access** (left sidebar in Atlas)
2. Check if your current IP is listed
3. If NOT listed:
   - Click **"+ ADD IP ADDRESS"**
   - Click **"ALLOW ACCESS FROM ANYWHERE"** (adds `0.0.0.0/0`) for development
   - Click **Confirm**
4. **Wait 1-2 minutes** for changes to propagate

#### Step C: Verify the Connection String
The `.env` file should have:
```env
MONGO_URI=[MONGODB URI REDACTED]
```
**File location:** `AI_RAG/backend/.env` (line 10)

#### Step D: Test Connection
After doing Steps A and B, run:
```bash
cd AI_RAG/backend
python test_conn.py
```
Expected output: `SUCCESS! Connected.`

---

## ERROR 2: GET `/placement/stats` → 500 Internal Server Error

### Error in Browser Console
```
GET http://localhost:8001/placement/stats 500 (Internal Server Error)    App.jsx:70
```

### Where It Appears
- Browser DevTools → Console tab (red error)
- Fires on Dashboard page load (automatically by `fetchStats()` in `App.jsx` line 67-77)

### Root Cause
The `/placement/stats` endpoint (main.py line 547-598) calls:
```python
client = get_global_mongo_client()     # ← Fails because MongoDB auth fails
db = client[DB_NAME]                   # ← client is None
coll = db[RECORDS_COLLECTION]          # ← NoneType error
```

When `get_global_mongo_client()` returns `None` (auth failure), the endpoint raises:
```python
raise HTTPException(status_code=503, detail="Database not available")
```

But the actual error is caught as a 500 because the auth exception propagates before the None check.

### Solution
**This error is automatically fixed once Error #1 (MongoDB auth) is resolved.**

The code logic is correct — it checks `if not client` and returns 503. However, the `get_global_mongo_client()` function caches the failure, so restarting the backend is needed after fixing Atlas credentials.

**After fixing MongoDB credentials:**
```bash
# Restart the backend
cd AI_RAG/backend
python main.py
```

---

## ERROR 3: POST `/placement/chat` → 500 Internal Server Error

### Error in Browser Console
```
POST http://localhost:8001/placement/chat 500 (Internal Server Error)    App.jsx:618
```

### What the User Sees
The chatbot displays the raw error message:
```
bad auth : authentication failed, full error: {'ok': 0, 'errmsg': 'bad auth : authentication failed', 'code': 8000, 'codeName': 'AtlasError'}
```

### Root Cause
Same as Error #2. The `/placement/chat` endpoint (main.py line 412-476):
```python
client = get_global_mongo_client()   # ← Returns None (auth failure)
if not client:
    raise HTTPException(status_code=503, detail="Database not available")
db = client[DB_NAME]
retrieval = hybrid_retrieve(db, query.question)   # ← Never reached
```

The error message leaks because the exception is caught in the general `except` block (line 474-476) which passes the raw MongoDB error string.

### Solution
**This error is automatically fixed once Error #1 (MongoDB auth) is resolved.**

Additionally, the error handling can be improved to show a user-friendly message instead of raw error details. See the code fix section below.

---

## ERROR 4: Sidebar Shows "MongoDB Connected" Despite Auth Failure

### What Happens
- Sidebar under "DATA STATUS" shows: ✅ **MongoDB Connected**
- But all API calls fail with authentication errors

### Root Cause
The `/placement/db-status` endpoint (main.py line 819-846) calls `get_global_mongo_client()`. Due to the cached `_mongo_client` global variable (line 126), if a previous connection attempt partially succeeded (TCP handshake OK but auth failed), the function may return a client object that appears valid but can't authenticate.

The `get_global_mongo_client()` function at line 128-147:
```python
def get_global_mongo_client():
    global _mongo_client
    if _mongo_client:              # ← Returns cached (broken) client
        return _mongo_client
    ...
    _mongo_client = MongoClient(MONGO_URI, **opts)
    _mongo_client.admin.command("ping")   # ← This should catch auth errors
```

The `MongoClient()` constructor doesn't immediately connect — it's lazy. The `ping` command should catch the error, but if the client was cached from a previous call chain, it returns the stale object.

### Solution
**This is automatically fixed once Error #1 is resolved.** The cached client will successfully authenticate and all status checks will work correctly.

---

## ERROR 5: UnicodeEncodeError in Windows Console

### Error
```
UnicodeEncodeError: 'charmap' codec can't encode character '\u274c' in position 4: character maps to <undefined>
```

### Root Cause
Python scripts use emoji characters (✅ ❌) in print statements, but Windows PowerShell uses `cp1252` encoding by default, which doesn't support Unicode emojis.

### Solution
Run this before executing Python scripts:
```powershell
$env:PYTHONIOENCODING = "utf-8"
```

Or modify the scripts to use ASCII alternatives:
```python
# Instead of: print(f"✅ Connected!")
print(f"[OK] Connected!")
# Instead of: print(f"❌ Failed!")
print(f"[FAIL] Failed!")
```

---

## Complete Fix Checklist

### Priority 1: Fix MongoDB Atlas Credentials (Required)
- [ ] Login to MongoDB Atlas (cloud.mongodb.com)
- [ ] Go to **Database Access** → Verify/create user `ksidhusidhu2112_db_user` with password `Rfx5QcZbaU02coV1`
- [ ] Set user role to **Atlas admin** or **readWriteAnyDatabase**
- [ ] Go to **Network Access** → Add `0.0.0.0/0` (allow all IPs for development)
- [ ] Wait 1-2 minutes for propagation

### Priority 2: Verify `.env` Configuration (Already Done)
```env
MONGO_URI=[MONGODB URI REDACTED]
```

### Priority 3: Test & Restart
- [ ] Run `python test_conn.py` to verify connection
- [ ] Restart backend: `python main.py`
- [ ] Refresh frontend at `http://localhost:3000`

### Priority 4: Process PDFs (After DB is Connected)
- [ ] Go to **Process PDFs** page in the frontend
- [ ] Click **Process All PDFs** to ingest placement data from:
  - Placements 2021.pdf
  - Placements 2022.pdf
  - Placements 2023.pdf
  - Placements 2024.pdf
  - Placements 2025.pdf
  - Placements 2026.pdf

### Priority 5: Create Vector Search Index (After Processing)
In MongoDB Atlas:
1. Go to **Browse Collections** → `learnhub_db` → `placement_documents`
2. Click **Search Indexes** → **Create Index**
3. Index name: `placement_vector_index`
4. Use JSON configuration:
```json
{
  "fields": [
    { "type": "vector", "path": "embedding", "numDimensions": 384, "similarity": "cosine" },
    { "type": "filter", "path": "year" },
    { "type": "filter", "path": "company" }
  ]
}
```

---

## Architecture Overview

```
Frontend (React, localhost:3000)
    ├─ Dashboard → GET /placement/stats
    ├─ AI Chatbot → POST /placement/chat (Placement Mode)
    │              → POST /chat (General Mode)
    ├─ Company Search → GET /placement/companies
    └─ Process PDFs → POST /placement/process

Backend (FastAPI, localhost:8001)
    ├─ main.py → API routes, LLM setup, MongoDB connection
    ├─ placement_rag.py → Hybrid RAG (Vector Search + Aggregation)
    ├─ pdf_processor.py → PDF extraction, embedding generation
    └─ .env → Credentials (MONGO_URI, API keys)

MongoDB Atlas (cluster0.eorvcka.mongodb.net)
    └─ learnhub_db
        ├─ placement_records → Structured company/salary/year data
        ├─ placement_documents → Text chunks with embeddings (384-dim)
        └─ chat_history → Conversation history
```

---

## Current .env Configuration

| Variable         | Value                                      | Status |
|------------------|--------------------------------------------|--------|
| PROVIDER         | xai                                        | ✅ OK  |
| MODEL_NAME       | grok-3-mini                                | ✅ OK  |
| EMBEDDING_MODEL  | sentence-transformers/all-MiniLM-L6-v2     | ✅ OK  |
| PORT             | 8001                                       | ✅ OK  |
| MONGO_URI        | [MONGODB URI REDACTED]      | ❌ Auth Fails |
| GOOGLE_API_KEY   | Set                                        | ✅ OK  |
| XAI_API_KEY      | Set                                        | ✅ OK  |
| GROQ_API_KEY     | Set                                        | ✅ OK  |

---

**End of Report**
# Historical troubleshooting notes (2026-11-12)

Credentials found in this report have been redacted. Provider and setup details below describe an earlier configuration; the current application uses local Ollama only. See `README.md` for current instructions.

