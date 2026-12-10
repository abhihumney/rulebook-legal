FROM python:3.12-slim
RUN false

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy

COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src/ ./src/

RUN uv sync --frozen --no-dev --extra web --extra drive \
    && mkdir -p /data/web_uploads

VOLUME ["/data"]
EXPOSE 8000

CMD ["uv", "run", "--no-sync", "rulebook", "serve", "--host", "0.0.0.0", "--port", "8000", "--playbook", "/data/playbook.yaml", "--db", "/data/rulebook.db", "--uploads-dir", "/data/web_uploads"]
