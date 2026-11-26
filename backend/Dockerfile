# CARGONEX API: Gunicorn + Uvicorn workers. WeasyPrint needs pango/harfbuzz and fonts.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz0b libharfbuzz-subset0 \
      fonts-inter fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml alembic.ini ./
COPY alembic ./alembic
COPY app ./app
# Editable install keeps app/templates next to the code. uvicorn-worker replaces the
# deprecated uvicorn.workers module.
RUN pip install --no-cache-dir -e . uvicorn-worker

RUN useradd --system --uid 10001 cargonex && mkdir -p /app/storage && chown cargonex /app/storage
USER cargonex

EXPOSE 8000
# Only Nginx can reach this port (compose network), so trusting its X-Forwarded-For is safe;
# it makes the audit log record the real client IP.
CMD ["gunicorn", "app.main:app", "-k", "uvicorn_worker.UvicornWorker", "-w", "3", \
     "-b", "0.0.0.0:8000", "--forwarded-allow-ips", "*", "--access-logfile", "-", "--timeout", "60"]
