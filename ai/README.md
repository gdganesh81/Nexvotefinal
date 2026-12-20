# NexVote AI service

FastAPI service that the backend calls for summaries, plain-language
explanations, duplicate detection, discussion summaries and risk checks.

## Run it

    cd ai
    python3 -m venv venv
    source venv/bin/activate
    pip install -r requirements.txt
    uvicorn main:app --port 8000

Check it: open http://localhost:8000/health or http://localhost:8000/docs.

## Modes

AI_MODE=lite (default) uses small built-in methods and downloads nothing:
sentence-ranking summaries, hashed word-vector embeddings, keyword rules for
risk and discussion pros/cons. Good enough to develop and demo with.

AI_MODE=full uses the HuggingFace models (BART summaries, MiniLM embeddings,
NLLB translation). Install `pip install -r requirements-models.txt` first. The
first request for each model downloads it. If a model cannot load, that
feature falls back to lite and the reason shows up under /health.

Do not switch modes after embeddings are stored in the database. Lite and
full vectors live in different spaces and cannot be compared with each other.

## Settings (environment variables)

- AI_API_KEY: if set, the backend must send the same value in the X-API-Key header
- AI_MODE: lite or full
- AI_SERVICE_PORT: default 8000
- MAX_SUMMARY_TOKENS: default 200
- SUMMARIZER_MODEL, EMBEDDING_MODEL, TRANSLATION_MODEL: model names for full mode

## Tests

    python3 -m unittest discover tests
