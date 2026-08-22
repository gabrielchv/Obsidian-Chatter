FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends git openssh-client \
    && rm -rf /var/lib/apt/lists/*

# Build wheels + bake the embedding model into a cached layer.
RUN pip install --no-cache-dir --upgrade pip setuptools wheel
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir -e . && \
    python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('intfloat/multilingual-e5-small')"

COPY skills ./skills
COPY web ./web

EXPOSE 8080

CMD ["uvicorn", "chatter.api.main:app", "--host", "0.0.0.0", "--port", "8080"]
