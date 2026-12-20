"""
NexVote AI service (FastAPI).

Endpoints used by the backend (backend/src/services/ai.ts):
  GET  /health
  POST /summarize            {text}                           -> {summary}
  POST /explain-simple       {title, text}                    -> {explanation}
  POST /embed                {text}                           -> {embedding}
  POST /compare-similar      {base_text, candidate_texts}     -> {items}
  POST /summarize-discussion {proposal_text, comments}        -> {summary, key_pros, key_cons, comment_count}
  POST /analyze-risk         {text}                           -> {risk_score, flags, recommendation}
  POST /translate            {text, source_lang, target_lang} -> {translation}   (AI_MODE=full only)

AI_MODE=lite (default) needs no model downloads. AI_MODE=full uses HuggingFace
models where they can be loaded and quietly falls back to lite where they cannot.
"""
import hmac
import logging
import os
from typing import List, Optional

import uvicorn
from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

import nlp
from models import ModelHub, NLLB_CODES

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper())
log = logging.getLogger("nexvote.ai")

API_KEY = os.getenv("AI_API_KEY", "").strip()
MODE = os.getenv("AI_MODE", "lite").strip().lower()
MAX_SUMMARY_TOKENS = int(os.getenv("MAX_SUMMARY_TOKENS", "200"))

hub = ModelHub(
    enabled=(MODE == "full"),
    summarizer=os.getenv("SUMMARIZER_MODEL", "facebook/bart-large-cnn"),
    embedder=os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"),
    translator=os.getenv("TRANSLATION_MODEL", "facebook/nllb-200-distilled-600M"),
)

app = FastAPI(title="NexVote AI Service", version="1.0.0")


def verify_key(x_api_key: Optional[str] = Header(default=None, alias="X-API-Key")) -> None:
    """If AI_API_KEY is set, every request (except /health) must send it."""
    if not API_KEY:
        return
    if not x_api_key or not hmac.compare_digest(x_api_key, API_KEY):
        raise HTTPException(status_code=401, detail="Invalid API key")


# ── request bodies ───────────────────────────────────────────────────────────

class TextIn(BaseModel):
    text: str = Field(..., max_length=100000)


class ExplainIn(BaseModel):
    title: str = Field(default="", max_length=1000)
    text: str = Field(..., max_length=100000)


class TranslateIn(BaseModel):
    text: str = Field(..., max_length=20000)
    source_lang: str
    target_lang: str


class CompareIn(BaseModel):
    base_text: str = Field(..., max_length=100000)
    candidate_texts: List[str] = Field(default_factory=list, max_length=500)


class DiscussionIn(BaseModel):
    proposal_text: str = Field(default="", max_length=100000)
    comments: List[str] = Field(default_factory=list, max_length=1000)


# ── helpers ──────────────────────────────────────────────────────────────────

def _summary(text: str) -> str:
    if nlp.word_count(text) >= 60:
        model_summary = hub.summarize(text, MAX_SUMMARY_TOKENS)
        if model_summary:
            return model_summary
    return nlp.summarize_lite(text, max_words=MAX_SUMMARY_TOKENS)


def _embedding(text: str) -> List[float]:
    vector = hub.embed(text)
    return vector if vector is not None else nlp.embed_lite(text)


# ── endpoints ────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {
        "status": "ok",
        "mode": MODE,
        "embedding_dimension": nlp.EMBEDDING_DIM,
        "model_errors": hub.errors,
    }


@app.post("/summarize", dependencies=[Depends(verify_key)])
def summarize(body: TextIn):
    return {"summary": _summary(body.text)}


@app.post("/explain-simple", dependencies=[Depends(verify_key)])
def explain_simple(body: ExplainIn):
    return {"explanation": nlp.explain_simple_lite(body.title, body.text)}


@app.post("/embed", dependencies=[Depends(verify_key)])
def embed(body: TextIn):
    return {"embedding": _embedding(body.text), "dimension": nlp.EMBEDDING_DIM}


@app.post("/compare-similar", dependencies=[Depends(verify_key)])
def compare_similar(body: CompareIn):
    base = _embedding(body.base_text)
    items = [
        {"index": i, "similarity": round(nlp.cosine(base, _embedding(candidate)), 4)}
        for i, candidate in enumerate(body.candidate_texts)
    ]
    items.sort(key=lambda item: item["similarity"], reverse=True)
    return {"items": items}


@app.post("/summarize-discussion", dependencies=[Depends(verify_key)])
def summarize_discussion(body: DiscussionIn):
    return nlp.summarize_discussion_lite(body.proposal_text, body.comments)


@app.post("/analyze-risk", dependencies=[Depends(verify_key)])
def analyze_risk(body: TextIn):
    return nlp.analyze_risk_lite(body.text)


@app.post("/translate", dependencies=[Depends(verify_key)])
def translate(body: TranslateIn):
    source = body.source_lang.lower()
    target = body.target_lang.lower()
    if source not in NLLB_CODES or target not in NLLB_CODES:
        raise HTTPException(status_code=400, detail="Supported languages: " + ", ".join(NLLB_CODES))
    if source == target or not body.text.strip():
        return {"translation": body.text}
    result = hub.translate(body.text, source, target)
    if result is None:
        raise HTTPException(
            status_code=501,
            detail="Translation needs AI_MODE=full and the packages in requirements-models.txt",
        )
    return {"translation": result}


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=int(os.getenv("AI_SERVICE_PORT", "8000")))
