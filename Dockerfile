
FROM python:3.15.3-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV COMPANY_DATA_SOURCE=postgres
ENV DB_CONNECTION_MODE=connector

COPY requirements.txt .

RUN python -m pip install --no-cache-dir -r requirements.txt && python -m pip check

COPY company_api.py database.py schemas.py ./

USER 65532:65532

EXPOSE 8080

CMD ["sh", "-c", "exec python -m uvicorn company_api:app --host 0.0.0.0 --port ${PORT:-8080}"]
