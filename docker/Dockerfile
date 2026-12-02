# One Dockerfile, one image per product.
#
#   docker build -f docker/Dockerfile --target command     -t neo-erp-command .
#   docker build -f docker/Dockerfile --target sales       -t neo-erp-sales .
#   docker build -f docker/Dockerfile --target procurement -t neo-erp-procurement .
#
# Every image holds the platform plus the whole codebase; NEO_ERP_PRODUCTS
# decides which product's routes it serves. docker-compose.yml wires them up.

FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY alembic.ini ./
COPY migrations ./migrations
COPY neo_erp ./neo_erp
COPY tests ./tests

RUN useradd --create-home appuser
USER appuser

# --- One-shot: apply migrations and load sample data (both seeds are safe to re-run).
FROM base AS migrate
CMD ["sh", "-c", "alembic upgrade head && python -m neo_erp.seed && python -m neo_erp.platform.seed && python -m neo_erp.procurement.seed"]

# --- Event worker: delivers outbox events between products.
FROM base AS worker
CMD ["python", "-m", "neo_erp.platform.worker"]

# --- An API server. The product images below only change NEO_ERP_PRODUCTS.
FROM base AS server
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health')" || exit 1
CMD ["uvicorn", "neo_erp.main:app", "--host", "0.0.0.0", "--port", "8000"]

FROM server AS sales
ENV NEO_ERP_PRODUCTS=sales

FROM server AS procurement
ENV NEO_ERP_PRODUCTS=procurement

# --- Command Centre: every product in one container. The default target.
FROM server AS command
ENV NEO_ERP_PRODUCTS=all
