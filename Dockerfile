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

# Telethon writes its session here; mounted as a volume so a login survives
# container rebuilds. Losing it means re-doing the interactive phone login.
RUN mkdir -p /app/sessions

CMD ["python", "-m", "oppfilter.worker"]
