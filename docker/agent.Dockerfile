# Claude Code in a container: the local stand-in for Amazon Bedrock. Not used on AWS.
FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates git \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --uid 1000 agent \
    && mkdir -p /work /home/agent/.claude \
    && chown -R agent:agent /work /home/agent

USER agent
ENV PATH="/home/agent/.local/bin:${PATH}"
ENV CLAUDE_CONFIG_DIR=/home/agent/.claude
ENV DISABLE_AUTOUPDATER=1

RUN curl -fsSL https://claude.ai/install.sh | bash
RUN claude --version

WORKDIR /work
