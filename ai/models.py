"""
Optional HuggingFace models, used only when AI_MODE=full.

Every method returns None when the model is switched off or cannot be
loaded, and main.py then falls back to the lightweight versions in nlp.py.
Models are loaded the first time they are needed, not at start-up.
"""
import logging
import threading
from typing import Dict, List, Optional

log = logging.getLogger("nexvote.ai.models")

NLLB_CODES = {
    "en": "eng_Latn",
    "ta": "tam_Taml",
    "hi": "hin_Deva",
    "kn": "kan_Knda",
    "ml": "mal_Mlym",
    "te": "tel_Telu",
}


class ModelHub:
    def __init__(self, enabled: bool, summarizer: str, embedder: str, translator: str):
        self.enabled = enabled
        self.names = {"summarizer": summarizer, "embedder": embedder, "translator": translator}
        self._loaded: Dict[str, object] = {}
        self.errors: Dict[str, str] = {}
        self._lock = threading.Lock()

    # ── loading ──
    def _load_seq2seq(self, key: str):
        from transformers import AutoModelForSeq2SeqLM, AutoTokenizer
        name = self.names[key]
        log.info("Loading %s model %s (first use, this can take a while)", key, name)
        tokenizer = AutoTokenizer.from_pretrained(name)
        model = AutoModelForSeq2SeqLM.from_pretrained(name)
        model.eval()
        return tokenizer, model

    def _get(self, key: str):
        if not self.enabled or key in self.errors:
            return None
        with self._lock:
            if key in self._loaded:
                return self._loaded[key]
            try:
                if key == "embedder":
                    from sentence_transformers import SentenceTransformer
                    self._loaded[key] = SentenceTransformer(self.names[key])
                else:
                    self._loaded[key] = self._load_seq2seq(key)
            except Exception as exc:  # missing package, no network, out of memory ...
                self.errors[key] = "%s: %s" % (type(exc).__name__, exc)
                log.warning("Could not load %s model, using lite fallback: %s", key, self.errors[key])
                return None
            return self._loaded[key]

    # ── features ──
    def summarize(self, text: str, max_tokens: int) -> Optional[str]:
        loaded = self._get("summarizer")
        if loaded is None:
            return None
        try:
            import torch
            tokenizer, model = loaded
            inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=1024)
            with torch.no_grad():
                ids = model.generate(
                    **inputs,
                    max_length=max_tokens,
                    min_length=min(30, max_tokens // 2),
                    num_beams=4,
                    early_stopping=True,
                )
            return tokenizer.decode(ids[0], skip_special_tokens=True).strip()
        except Exception as exc:
            log.warning("Summarizer failed, using lite fallback: %s", exc)
            return None

    def embed(self, text: str) -> Optional[List[float]]:
        model = self._get("embedder")
        if model is None:
            return None
        try:
            vector = model.encode(text, normalize_embeddings=True)
            return [round(float(v), 6) for v in vector]
        except Exception as exc:
            log.warning("Embedder failed, using lite fallback: %s", exc)
            return None

    def translate(self, text: str, source: str, target: str) -> Optional[str]:
        loaded = self._get("translator")
        if loaded is None:
            return None
        try:
            import torch
            tokenizer, model = loaded
            tokenizer.src_lang = NLLB_CODES[source]
            inputs = tokenizer(text, return_tensors="pt", truncation=True, max_length=512)
            with torch.no_grad():
                ids = model.generate(
                    **inputs,
                    forced_bos_token_id=tokenizer.convert_tokens_to_ids(NLLB_CODES[target]),
                    max_length=512,
                    num_beams=4,
                )
            return tokenizer.decode(ids[0], skip_special_tokens=True).strip()
        except Exception as exc:
            log.warning("Translator failed: %s", exc)
            return None
