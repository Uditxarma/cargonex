FROM ghcr.io/astral-sh/uv:0.13.10 AS uv

# CARGONEX API: Gunicorn + Uvicorn workers. WeasyPrint needs pango/harfbuzz and fonts.
FROM python:3.12-slim
COPY --from=uv /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 \
      fonts-inter fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY app ./app
RUN uv sync --frozen --no-dev
ENV PATH="/app/.venv/bin:$PATH"

RUN useradd --system --uid 10001 cargonex && mkdir -p /app/storage && chown cargonex /app/storage
USER cargonex

EXPOSE 8000
# Compose publishes this port on 127.0.0.1 only, so just the host Nginx can reach it and
# trusting its X-Forwarded-For is safe; it makes the audit log record the real client IP.
# Never publish port 8000 on a public interface.
CMD ["gunicorn", "app.main:app", "-k", "uvicorn_worker.UvicornWorker", "-w", "3", \
     "-b", "0.0.0.0:8000", "--forwarded-allow-ips", "*", "--access-logfile", "-", "--timeout", "60"]
