FROM python:3.12-slim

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

EXPOSE 8000
# Apply migrations, load sample data (both seeds are safe to re-run), then start the API.
CMD ["sh", "-c", "alembic upgrade head && python -m neo_erp.seed && python -m neo_erp.procurement.seed && uvicorn neo_erp.main:app --host 0.0.0.0 --port 8000"]
