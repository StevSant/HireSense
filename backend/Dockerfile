FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    texlive-xetex texlive-fonts-recommended texlive-fonts-extra \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock* ./
RUN uv sync --frozen --no-dev

COPY src/ src/
COPY alembic/ alembic/
COPY alembic.ini .

EXPOSE 8000

# Migrate, then serve. Safe because the app runs as exactly one worker, so two
# processes never race to upgrade. A failed migration stops the container instead
# of serving against an old schema.
CMD ["sh", "-c", "uv run python -m alembic upgrade head && exec uv run uvicorn hiresense.main:create_app --factory --host 0.0.0.0 --port 8000"]
