FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini .
COPY migrations/ ./migrations/
COPY oppfilter/ ./oppfilter/
COPY scripts/ ./scripts/
COPY analytics/ ./analytics/
COPY channels_pack.txt .

RUN mkdir -p /app/sessions \
    && useradd --create-home --uid 10001 appuser \
    && chown -R appuser:appuser /app
USER appuser

CMD ["python", "-m", "oppfilter.bot"]
