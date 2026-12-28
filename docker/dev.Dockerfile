# Local image for the CLI, API, worker and the stand-in for SQS.
# It extends the Claude Code image from experiments/experiment-1.
FROM devflow-agent
USER root
COPY requirements.txt requirements-dev.txt /tmp/
# Long timeout and a kept download cache: a slow connection can retry without starting over.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout 120 --retries 10 -r /tmp/requirements-dev.txt
USER agent
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
