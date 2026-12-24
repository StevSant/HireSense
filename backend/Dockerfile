FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    texlive-xetex texlive-fonts-recommended texlive-fonts-extra \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

COPY pyproject.toml uv.lock* ./
# Dependencies only, so a source change does not reinstall them. The cache mount
# keeps uv's downloads out of the image while letting later builds reuse them.
# It is a separate filesystem, so uv has to copy rather than hardlink.
ENV UV_LINK_MODE=copy
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev --no-install-project

COPY src/ src/
RUN --mount=type=cache,target=/root/.cache/uv uv sync --frozen --no-dev

COPY alembic/ alembic/
COPY alembic.ini .

EXPOSE 8000

# Migrate, then serve. Safe because the app runs as exactly one worker, so two
# processes never race to upgrade. A failed migration stops the container instead
# of serving against an old schema.
#
# Runs the venv directly rather than through `uv run`, which would re-sync on
# every start and download the dev group, so the container needed internet to boot.
ENV PATH="/app/.venv/bin:$PATH"
CMD ["sh", "-c", "python -m alembic upgrade head && exec uvicorn hiresense.main:create_app --factory --host 0.0.0.0 --port 8000"]
