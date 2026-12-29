# Production image for the API and the worker. It uses Bedrock, so it has no Claude Code.
FROM python:3.12-slim
RUN useradd --create-home --uid 1000 app
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src src
COPY cases cases
COPY migrations migrations
COPY web web
USER app
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 AGENTCRASH_PROVIDER=bedrock
EXPOSE 8000
CMD ["uvicorn", "agentcrash.server.api:app", "--host", "0.0.0.0", "--port", "8000"]
