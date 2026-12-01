FROM python:3.12-slim

WORKDIR /app

COPY traffic-predictor/requirements.txt ./requirements.txt

RUN pip install --no-cache-dir -r requirements.txt

COPY traffic-predictor/app/ ./app/
COPY traffic-predictor/tests/fixtures/EXAMPLE_ONLY_history_metadata.json ./demo-data/
COPY traffic-predictor/tests/fixtures/EXAMPLE_ONLY_historical_traffic.csv ./demo-data/

COPY shared/ ./shared/

ENV PORT=8080

EXPOSE 8080

CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
