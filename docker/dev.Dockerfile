# Local image for the CLI, API, worker and the stand-in for SQS.
# It extends the Claude Code image from experiments/experiment-1.
FROM devflow-agent
USER root
COPY requirements.txt requirements-local.txt /tmp/
# Packages in the wheels folder are used without the internet. Without them, pip downloads
# from PyPI and keeps finished files, so a slow connection can retry.
RUN --mount=type=bind,source=wheels,target=/wheels \
    --mount=type=cache,target=/root/.cache/pip \
    if ls /wheels/*.whl > /dev/null 2>&1; then \
      pip install --no-index --find-links /wheels -r /tmp/requirements-local.txt; \
    else \
      pip install --timeout 120 --retries 10 -r /tmp/requirements-local.txt; \
    fi
USER agent
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
