# Local image for the CLI, API, worker and the stand-in for SQS.
FROM agentcrash-agent
USER root
COPY requirements.txt requirements-local.txt /tmp/
# Packages in the wheels folder are used without the internet. If one is missing, pip downloads
# it from PyPI and keeps finished files, so a slow connection can retry.
RUN --mount=type=bind,source=wheels,target=/wheels \
    --mount=type=cache,target=/root/.cache/pip \
    pip install --no-index --find-links /wheels -r /tmp/requirements-local.txt \
    || pip install --timeout 120 --retries 10 --find-links /wheels -r /tmp/requirements-local.txt
USER agent
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
