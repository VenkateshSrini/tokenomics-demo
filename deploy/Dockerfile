# AgentCore Runtime image. Build for linux/arm64:  docker buildx build --platform linux/arm64 -f deploy/Dockerfile .
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_NO_CACHE=1

# uv (not pip) installs the project; Gradio is not needed in the container (no [ui] extra).
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /srv
COPY pyproject.toml README.md ./
COPY libs/tokenomics_kit ./libs/tokenomics_kit
COPY app ./app
RUN uv pip install --system ./libs/tokenomics_kit .

RUN useradd --create-home --uid 10001 agent && mkdir -p /tmp/tokenomics && chown agent /tmp/tokenomics
USER agent

EXPOSE 8080
CMD ["python", "-m", "app.agentcore_entry"]
