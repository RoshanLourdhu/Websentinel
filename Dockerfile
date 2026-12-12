FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WEBSENTINEL_DB_PATH=/app/sentinel.db \
    WEBSENTINEL_OPEN_BROWSER=false \
    WEBSENTINEL_READ_ONLY_DEMO=true \
    WEBSENTINEL_ALLOW_PRIVATE_TARGETS=false \
    WEBSENTINEL_MAX_WORKERS=4

WORKDIR /app

COPY requirements-production.txt .
RUN pip install --no-cache-dir -r requirements-production.txt

COPY app.py index.html ./
COPY websentinel ./websentinel
COPY static ./static
COPY data ./data
COPY models ./models

EXPOSE 8080

CMD ["python", "-m", "websentinel.server"]
