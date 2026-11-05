# Dev and CI image: Python and Java versions match the Synapse Spark 3.5 runtime
# (see docs/research/2026-11-05-local-slice.md).
FROM python:3.11.11-slim-bookworm

COPY --from=eclipse-temurin:11-jre /opt/java/openjdk /opt/java/openjdk
COPY --from=ghcr.io/astral-sh/uv:0.9.24 /uv /uvx /bin/

ENV JAVA_HOME=/opt/java/openjdk \
    PATH=/opt/java/openjdk/bin:$PATH \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system safe.directory '*'

# Install dependencies into /opt/venv so the bind-mounted repository does not shadow them.
WORKDIR /deps
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-install-project

WORKDIR /work
