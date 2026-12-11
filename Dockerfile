FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

COPY --from=ghcr.io/astral-sh/uv:0.13.14@sha256:c27ad011934a5ce853963fef628d402706dac38f6621bf9ccdae416e8fb225e8 /uv /uvx /bin/

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    HOME=/home/rulebook \
    UV_CACHE_DIR=/home/rulebook/.cache/uv

COPY pyproject.toml uv.lock README.md PYPI_README.md LICENSE ./
COPY src/ ./src/

RUN uv sync --frozen --no-dev --extra web --extra drive \
    && groupadd --gid 10001 rulebook \
    && useradd --uid 10001 --gid rulebook --home-dir /home/rulebook --create-home rulebook \
    && mkdir -p /data/web_uploads /home/rulebook/.cache/uv \
    && chown -R rulebook:rulebook /app /data /home/rulebook

VOLUME ["/data"]
EXPOSE 8000
USER rulebook

CMD ["uv", "run", "--no-sync", "rulebook", "serve", "--host", "0.0.0.0", "--port", "8000", "--playbook", "/data/playbook.yaml", "--db", "/data/rulebook.db", "--uploads-dir", "/data/web_uploads"]
