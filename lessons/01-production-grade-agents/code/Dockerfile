FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NEO_ERP_DATABASE_URL=sqlite:////data/neo_erp.db

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY neo_erp ./neo_erp

# Run as a non-root user; the database lives in a volume at /data.
RUN useradd --create-home appuser && mkdir /data && chown appuser /data
USER appuser

EXPOSE 8000
CMD ["sh", "-c", "python -m neo_erp.seed && uvicorn neo_erp.main:app --host 0.0.0.0 --port 8000"]
