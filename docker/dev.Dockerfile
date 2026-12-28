# Adds the project's packages to the Claude Code image from experiments/experiment-1.
FROM devflow-agent
USER root
RUN pip install --no-cache-dir "langgraph>=1.0,<2" "langgraph-checkpoint-sqlite>=3.0,<4"
USER agent
