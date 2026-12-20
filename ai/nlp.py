"""
Lightweight text tools for the NexVote AI service.

Everything in this file is plain Python (standard library only), so the
service can run on any laptop with no model downloads. The heavier
HuggingFace models in models.py are optional and only used when
AI_MODE=full.
"""
import hashlib
import math
import re
from collections import Counter
from typing import Dict, List

EMBEDDING_DIM = 384

STOPWORDS = set(
    "a an the and or but if of to in on at by for with from as is are was were be been being "
    "it its this that these those i we you they he she them our your their not no do does did "
    "have has had will would can could should may might shall about into over under than then "
    "so such also more most very just".split()
)

WORD_RE = re.compile(r"[\w']+", re.UNICODE)
TERMINAL = ".!?\u0964"  # includes the Devanagari danda used in Hindi


def tokenize(text: str) -> List[str]:
    return WORD_RE.findall((text or "").replace("\u2019", "'").lower())


def content_tokens(text: str) -> List[str]:
    return [t for t in tokenize(text) if t not in STOPWORDS and len(t) > 1]


def word_count(text: str) -> int:
    return len(tokenize(text))


def split_sentences(text: str) -> List[str]:
    out: List[str] = []
    for line in (text or "").replace("\r", "").split("\n"):
        line = line.strip()
        if not line:
            continue
        for part in re.split(r"(?<=[.!?\u0964])\s+", line):
            part = part.strip()
            if part:
                out.append(part)
    return out


def _truncate_words(text: str, max_words: int) -> str:
    words = text.split()
    if len(words) <= max_words:
        return text
    return " ".join(words[:max_words]).rstrip(",;:") + "..."


def _truncate_chars(text: str, limit: int = 240) -> str:
    text = text.strip()
    return text if len(text) <= limit else text[: limit - 3] + "..."


# ── Embeddings ───────────────────────────────────────────────────────────────

def _stable_hash(token: str) -> int:
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    return int.from_bytes(digest, "big")


def embed_lite(text: str, dim: int = EMBEDDING_DIM) -> List[float]:
    """
    Hashed bag-of-words vector (unigrams and bigrams), length-normalised.
    Near-duplicate texts get a high cosine similarity. It is not as smart as
    a neural model, but it needs no download and is fully deterministic.
    """
    words = content_tokens(text)
    vec = [0.0] * dim

    def add(counter: Counter, weight: float) -> None:
        for feature, count in counter.items():
            h = _stable_hash(feature)
            sign = 1.0 if (h >> 63) & 1 else -1.0
            vec[h % dim] += sign * weight * (1.0 + math.log(count))

    add(Counter(words), 1.0)
    add(Counter(a + " " + b for a, b in zip(words, words[1:])), 0.5)

    norm = math.sqrt(sum(v * v for v in vec))
    if norm == 0:
        return vec
    return [round(v / norm, 6) for v in vec]


def cosine(a: List[float], b: List[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


# ── Summaries ────────────────────────────────────────────────────────────────

def summarize_lite(text: str, max_words: int = 200, max_sentences: int = 3) -> str:
    """Pick the most representative sentences and keep them in original order."""
    segments = split_sentences(text)
    if not segments:
        return ""

    # A short first line with no end punctuation is almost always a title.
    if len(segments) > 1 and word_count(segments[0]) <= 14 and segments[0][-1] not in TERMINAL:
        segments = segments[1:]

    if sum(word_count(s) for s in segments) <= 45:
        return _truncate_words(" ".join(segments), max_words)

    freq = Counter(t for s in segments for t in content_tokens(s))
    scored = []
    for i, seg in enumerate(segments):
        toks = content_tokens(seg)
        if len(toks) < 3:
            continue
        score = sum(freq[t] for t in toks) / math.sqrt(len(toks))
        if i == 0:
            score *= 1.3
        elif i == 1:
            score *= 1.1
        scored.append((score, i))

    if not scored:
        return _truncate_words(" ".join(segments), max_words)

    best = sorted(scored, reverse=True)[:max_sentences]
    chosen = sorted(best, key=lambda pair: pair[1])
    return _truncate_words(" ".join(segments[i] for _, i in chosen), max_words)


def explain_simple_lite(title: str, text: str) -> str:
    summary = summarize_lite(text, max_words=70, max_sentences=2)
    parts = []
    title = (title or "").strip()
    if title:
        parts.append('This proposal is called "%s".' % title)
    if summary:
        parts.append("In short: %s" % summary)
    parts.append(
        "If you vote yes, you want it to go ahead. If you vote no, you want it stopped or changed. "
        "You can also abstain if you have no strong view."
    )
    return " ".join(parts)


# ── Discussion summary ───────────────────────────────────────────────────────

POSITIVE_RE = re.compile(
    r"support\w*|agree\w*|benefit\w*|good|great|improv\w*|help\w*|favou?r\w*|"
    r"effective|useful|fair|necessary|needed|beneficial"
)
NEGATIVE_RE = re.compile(
    r"concern\w*|risk\w*|oppos\w*|cost\w*|delay\w*|harm\w*|against|unclear|expensive|"
    r"problem\w*|worr\w*|waste\w*|unfair|bad|danger\w*|disagree\w*|reject\w*"
)
NEGATORS = {"not", "no", "never", "don't", "dont", "doesn't", "doesnt", "isn't", "isnt",
            "won't", "wont", "cannot", "can't", "cant", "without"}


def _stance(sentence: str):
    toks = tokenize(sentence)
    pos = neg = 0
    for i, tok in enumerate(toks):
        negated = any(w in NEGATORS for w in toks[max(0, i - 5):i])  # look back a few words
        if POSITIVE_RE.fullmatch(tok):
            if negated:
                neg += 1
            else:
                pos += 1
        elif NEGATIVE_RE.fullmatch(tok):
            if not negated:
                neg += 1
    return pos, neg


def _pick(items, limit: int = 3) -> List[str]:
    seen = set()
    out: List[str] = []
    for _, sentence in sorted(items, key=lambda x: x[0], reverse=True):
        key = sentence.lower()
        if key in seen:
            continue
        seen.add(key)
        out.append(_truncate_chars(sentence))
        if len(out) >= limit:
            break
    return out


def summarize_discussion_lite(proposal_text: str, comments: List[str]) -> Dict:
    cleaned = [str(c or "").strip()[:5000] for c in comments]
    cleaned = [c for c in cleaned if c]

    if not cleaned:
        focus = summarize_lite(proposal_text, max_words=40, max_sentences=1)
        summary = "No comments yet." + (" Proposal focus: %s" % focus if focus else "")
        return {"summary": summary, "key_pros": [], "key_cons": [], "comment_count": 0}

    pros, cons = [], []
    for comment in cleaned:
        for sentence in split_sentences(comment):
            if len(sentence) < 16:
                continue
            pos, neg = _stance(sentence)
            density = min(4, len(sentence) // 40)
            if pos > neg:
                pros.append((pos * 2 + density, sentence))
            elif neg > pos:
                cons.append((neg * 2 + density, sentence))

    keywords = [w for w, _ in Counter(t for c in cleaned for t in content_tokens(c) if len(t) >= 4).most_common(3)]
    summary = "%d comment%s: %d supportive and %d critical point%s." % (
        len(cleaned), "" if len(cleaned) == 1 else "s", len(pros), len(cons),
        "" if len(cons) == 1 else "s",
    )
    if keywords:
        summary += " Most discussed: %s." % ", ".join(keywords)

    return {
        "summary": summary,
        "key_pros": _pick(pros),
        "key_cons": _pick(cons),
        "comment_count": len(cleaned),
    }


# ── Risk analysis ────────────────────────────────────────────────────────────
# Kept deliberately cautious: the backend auto-hides content when the
# recommendation is "hide_and_review", so one weak signal must never reach it.

RISKY_TERMS_RE = re.compile(r"\b(scam|fraud|brigade|brigading|manipulate|bots?|bribe|bribery|spam)\b", re.I)
ABUSIVE_RE = re.compile(r"\b(idiots?|stupid|morons?|scum|dumb|shut up)\b", re.I)
LINK_RE = re.compile(r"(https?://|www\.)", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?<!\d)\+?\d[\d\s\-]{8,}\d(?!\d)")


def analyze_risk_lite(text: str) -> Dict:
    text = text or ""
    flags: List[str] = []
    score = 0.0

    if RISKY_TERMS_RE.search(text):
        flags.append("risky_terms")
        score += 0.3
    if ABUSIVE_RE.search(text):
        flags.append("abusive_language")
        score += 0.35
    if len(LINK_RE.findall(text)) > 3:
        flags.append("link_spam")
        score += 0.3
    if "!!!" in text or "???" in text:
        flags.append("aggressive_pattern")
        score += 0.15

    letters = [c for c in text if c.isalpha()]
    if len(letters) >= 20 and sum(c.isupper() for c in letters) / len(letters) > 0.7:
        flags.append("shouting")
        score += 0.15

    words = content_tokens(text)
    if len(words) >= 8 and Counter(words).most_common(1)[0][1] / len(words) > 0.4:
        flags.append("repetitive_text")
        score += 0.25

    if EMAIL_RE.search(text) or PHONE_RE.search(text):
        flags.append("contains_personal_info")
        score += 0.2

    risk_score = round(min(1.0, score), 2)
    if risk_score >= 0.7:
        recommendation = "hide_and_review"
    elif risk_score >= 0.35:
        recommendation = "flag_for_review"
    else:
        recommendation = "none"
    return {"risk_score": risk_score, "flags": flags, "recommendation": recommendation}
