# Adds the project's packages to the Claude Code image from experiments/experiment-1.
FROM devflow-agent
USER root
# Long timeout and a kept download cache: a slow connection can retry without starting over.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout 120 --retries 10 \
    "langgraph>=1.0,<2" "langgraph-checkpoint-sqlite>=3.0,<4"
USER agent
