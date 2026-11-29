FROM python:3.11-slim

WORKDIR /app

# Non-root user for container security
RUN useradd --create-home appuser

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY data ./data

RUN chown -R appuser:appuser /app
USER appuser

ENV TRADING_MODE=paper
ENV LIVE_TRADING_ENABLED=false
ENV BACKEND_HOST=0.0.0.0
ENV BACKEND_PORT=8000

EXPOSE 8000

# Default command runs the API server; override with `python -m app.worker`
# for a dedicated background-worker deployment (Railway / Render / Fly.io / VPS).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
