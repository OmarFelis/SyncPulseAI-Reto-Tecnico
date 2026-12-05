FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8000
WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 1000 syncpulse-secrets \
    && useradd --create-home --uid 10001 --groups syncpulse-secrets syncpulse

COPY app/ app/
COPY scripts/ scripts/
USER syncpulse
EXPOSE 8000

CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\""]
