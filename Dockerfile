FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    APP_ENV=development \
    DEMO_MODE=true \
    AI_PROVIDER=live \
    COOKIE_SECURE=true \
    PORT=8000 \
    RAG_STORAGE_DIR=/data/knowledge \
    RAG_SQLITE_PATH=/data/knowledge/courtflow_rag.sqlite \
    RAG_EMBEDDING_BACKEND=onnx_bge \
    RAG_ONNX_MODEL_DIR=/data/knowledge/models/bge-small-en-v1.5 \
    RAG_ONNX_EMBEDDINGS_PATH=/data/knowledge/embeddings_bge.npy \
    RAG_ONNX_CHUNK_IDS_PATH=/data/knowledge/chunk_ids_bge.json \
    RAG_RERANKER_ENABLED=auto \
    RAG_RERANKER_MODEL_DIR=/data/knowledge/models/ms-marco-MiniLM-L-6-v2 \
    RAG_ENTAILMENT_JUDGE=false \
    JUDI_CORPUS_ROOT=/data/judi_files

WORKDIR /app

# Create non-root runtime user and persistent data directories
RUN groupadd --system courtflow && useradd --system --gid courtflow --home /app courtflow \
    && mkdir -p /data/knowledge /data/judi_files /app/storage/knowledge \
    && chown -R courtflow:courtflow /app /data

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY --chown=courtflow:courtflow app ./app
COPY --chown=courtflow:courtflow db ./db
COPY --chown=courtflow:courtflow scripts ./scripts
COPY --chown=courtflow:courtflow eval ./eval
COPY --chown=courtflow:courtflow pyproject.toml VERSION ./

# Keep user DB inside persistent /data volume when symlinked or mounted
RUN ln -sfn /data/knowledge /app/storage/knowledge_data

USER courtflow

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.getenv(\"PORT\",\"8000\")}/health', timeout=4)"

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
