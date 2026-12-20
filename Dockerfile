FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    VIRTUAL_ENV=/opt/venv \
    PATH="/opt/venv/bin:$PATH"

RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libpq-dev libpq5 && \
    rm -rf /var/lib/apt/lists/* && \
    python -m venv "$VIRTUAL_ENV" && \
    "$VIRTUAL_ENV/bin/pip" install --no-cache-dir uv

WORKDIR /app
COPY src/pyproject.toml src/uv.lock src/.python-version ./
RUN uv sync --active --frozen --no-dev --no-install-project && \
    test -x "$VIRTUAL_ENV/bin/alembic"

COPY src/ .
RUN uv sync --active --frozen --no-dev && test -x "$VIRTUAL_ENV/bin/alembic"

CMD ["sh", "-c", "if [ \"${RUN_MIGRATIONS:-true}\" = \"true\" ]; then alembic upgrade head; fi && exec python main.py"]
