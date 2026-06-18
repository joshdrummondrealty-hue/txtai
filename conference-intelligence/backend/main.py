"""
Lauren Conference Intelligence — txtai backend

Accepts session JSON from the capture app, indexes it semantically,
and synthesizes patterns across sessions using an LLM.

Usage:
    pip install -r requirements.txt
    uvicorn main:app --reload --port 8000

Then POST sessions to /session and GET synthesis at /synthesize
"""

import json
import os
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from txtai import Embeddings, LLM

# ── Config ─────────────────────────────────────────────────────────
DATA_DIR = Path(os.getenv("CI_DATA_DIR", "./data"))
DATA_DIR.mkdir(exist_ok=True)

INDEX_PATH = str(DATA_DIR / "index")
SESSIONS_PATH = DATA_DIR / "sessions.json"

EMBED_MODEL = os.getenv("CI_EMBED_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
LLM_MODEL   = os.getenv("CI_LLM_MODEL",   "Qwen/Qwen3-0.6B")

# ── App setup ──────────────────────────────────────────────────────
app = FastAPI(title="Lauren Conference Intelligence API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve capture app at /app
capture_dir = Path(__file__).parent.parent / "capture"
if capture_dir.exists():
    app.mount("/app", StaticFiles(directory=str(capture_dir), html=True), name="capture")

# ── Lazy-init txtai (expensive — load once) ────────────────────────
_embeddings: Embeddings | None = None
_llm: LLM | None = None


def get_embeddings() -> Embeddings:
    global _embeddings
    if _embeddings is None:
        _embeddings = Embeddings(content=True, path=EMBED_MODEL)
        if Path(INDEX_PATH).exists():
            _embeddings.load(INDEX_PATH)
    return _embeddings


def get_llm() -> LLM:
    global _llm
    if _llm is None:
        _llm = LLM(LLM_MODEL)
    return _llm


# ── Session storage helpers ────────────────────────────────────────
def load_sessions() -> list[dict]:
    if not SESSIONS_PATH.exists():
        return []
    return json.loads(SESSIONS_PATH.read_text())


def save_sessions(sessions: list[dict]) -> None:
    SESSIONS_PATH.write_text(json.dumps(sessions, indent=2))


def session_to_chunks(s: dict) -> list[tuple[str, str, dict]]:
    """Convert a session dict into (id, text, meta) chunks for indexing."""
    field_map = {
        "trends":        "TREND",
        "friction":      "FRICTION",
        "language":      "LANGUAGE",
        "people":        "PERSON",
        "aiOpportunity": "AI_OPPORTUNITY",
        "followUp":      "FOLLOW_UP",
    }
    chunks = []
    for field, category in field_map.items():
        text = (s.get(field) or "").strip()
        if text:
            chunk_id = f"{s['id']}_{field}"
            meta = {
                "session_id":   s["id"],
                "event":        s.get("event", ""),
                "session_name": s.get("sessionName", ""),
                "timestamp":    s.get("timestamp", ""),
                "category":     category,
            }
            chunks.append((chunk_id, text, meta))
    return chunks


# ── Models ─────────────────────────────────────────────────────────
class SessionIn(BaseModel):
    id: int
    timestamp: str
    event: str = ""
    sessionName: str = ""
    trends: str = ""
    friction: str = ""
    language: str = ""
    people: str = ""
    aiOpportunity: str = ""
    followUp: str = ""


class SynthesisQuery(BaseModel):
    query: str = "What are the most repeated friction points and opportunities?"
    category: str | None = None  # filter by TREND, FRICTION, LANGUAGE, etc.
    top_k: int = 10


# ── Routes ─────────────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
def root():
    return """<html><body>
    <h2>Lauren Conference Intelligence API</h2>
    <ul>
      <li><a href="/app">Capture App</a></li>
      <li><a href="/docs">API Docs</a></li>
      <li><a href="/sessions">All Sessions</a></li>
    </ul>
    </body></html>"""


@app.post("/session")
def upsert_session(s: SessionIn):
    """Store or update a session and (re)index it in txtai."""
    sessions = load_sessions()
    existing_idx = next((i for i, x in enumerate(sessions) if x["id"] == s.id), None)

    session_dict = s.model_dump()
    if existing_idx is not None:
        sessions[existing_idx] = session_dict
    else:
        sessions.append(session_dict)
    save_sessions(sessions)

    # Re-index this session's chunks
    emb = get_embeddings()
    chunks = session_to_chunks(session_dict)
    if chunks:
        # Delete old chunks for this session if re-indexing
        try:
            emb.delete([f"{s.id}_{f}" for f in
                        ["trends","friction","language","people","aiOpportunity","followUp"]])
        except Exception:
            pass
        emb.index(chunks, index_field="text")
        emb.save(INDEX_PATH)

    return {"status": "ok", "session_id": s.id, "chunks_indexed": len(chunks)}


@app.get("/sessions")
def list_sessions():
    return load_sessions()


@app.get("/sessions/{session_id}")
def get_session(session_id: int):
    s = next((x for x in load_sessions() if x["id"] == session_id), None)
    if not s:
        raise HTTPException(status_code=404, detail="Session not found")
    return s


@app.delete("/sessions/{session_id}")
def delete_session(session_id: int):
    sessions = load_sessions()
    sessions = [s for s in sessions if s["id"] != session_id]
    save_sessions(sessions)

    emb = get_embeddings()
    try:
        emb.delete([f"{session_id}_{f}" for f in
                    ["trends","friction","language","people","aiOpportunity","followUp"]])
        emb.save(INDEX_PATH)
    except Exception:
        pass

    return {"status": "deleted"}


@app.post("/search")
def search(q: SynthesisQuery):
    """Semantic search across all captured notes."""
    emb = get_embeddings()
    if emb.count() == 0:
        return {"results": [], "message": "No data indexed yet."}

    where_clause = f"category = '{q.category}'" if q.category else None
    results = emb.search(q.query, limit=q.top_k, where=where_clause)
    return {"results": results}


@app.post("/synthesize")
def synthesize(q: SynthesisQuery):
    """
    Pull the most relevant captured notes via semantic search,
    then pass them to the LLM for pattern synthesis.
    """
    emb = get_embeddings()
    if emb.count() == 0:
        return {"synthesis": "No data indexed yet. Capture some sessions first."}

    # Retrieve relevant chunks
    results = emb.search(q.query, limit=q.top_k)
    context_lines = []
    for r in results:
        cat  = r.get("category", "")
        evt  = r.get("event", "")
        sess = r.get("session_name", "")
        text = r.get("text", "")
        context_lines.append(f"[{cat} | {evt} / {sess}] {text}")

    context = "\n".join(context_lines)

    prompt = f"""You are a business intelligence analyst for Lauren, a real estate professional.
Analyze the following conference notes and provide a concise synthesis.

Notes:
{context}

Synthesize:
1. Top repeated friction points (with exact phrases)
2. Repeated language worth turning into content hooks
3. Key trends emerging
4. Highest-leverage AI or system opportunity
5. One specific follow-up action Lauren should take this week

Be specific. Use exact quotes. Keep each point to 2–3 sentences."""

    llm = get_llm()
    response = llm(prompt, maxlength=600)

    return {
        "synthesis": response,
        "sources": len(results),
        "query": q.query,
    }


@app.get("/patterns")
def patterns():
    """
    Quick pattern report — count mentions by category across all sessions.
    No LLM required.
    """
    sessions = load_sessions()
    if not sessions:
        return {"message": "No sessions yet."}

    counts = {}
    all_phrases = {}

    for s in sessions:
        for field in ["trends", "friction", "language", "aiOpportunity", "followUp"]:
            text = (s.get(field) or "").strip()
            if text:
                counts[field] = counts.get(field, 0) + 1
                all_phrases.setdefault(field, []).append(text[:200])

    return {
        "session_count": len(sessions),
        "field_coverage": counts,
        "sample_phrases": all_phrases,
    }


@app.get("/export")
def export_text():
    """Export all sessions as plain text (same format as the capture app)."""
    sessions = load_sessions()
    if not sessions:
        return {"text": "No sessions captured yet."}

    lines = []
    for s in sessions:
        lines += [
            "━" * 40,
            f"EVENT: {s.get('event', '—')}",
            f"SESSION: {s.get('sessionName', '—')}",
            f"CAPTURED: {s.get('timestamp', '—')}",
            "━" * 40,
            "",
            "1. TRENDS",
            s.get("trends", "") or "(nothing)",
            "",
            "2. FRICTION",
            s.get("friction", "") or "(nothing)",
            "",
            "3. LANGUAGE",
            s.get("language", "") or "(nothing)",
            "",
            "4. PEOPLE",
            s.get("people", "") or "(nothing)",
            "",
            "5. AI / SYSTEM OPPORTUNITY",
            s.get("aiOpportunity", "") or "(nothing)",
            "",
            "6. FOLLOW-UP ACTION",
            s.get("followUp", "") or "(nothing)",
            "",
        ]

    return {"text": "\n".join(lines)}
