# Dev and CI image: Python and Java versions match the Synapse Spark 3.5 runtime
# (see docs/research/2026-11-05-local-slice.md).
FROM python:3.11.11-slim-bookworm

COPY --from=eclipse-temurin:11-jre /opt/java/openjdk /opt/java/openjdk
COPY --from=ghcr.io/astral-sh/uv:0.9.24 /uv /uvx /bin/
COPY --from=hashicorp/terraform:1.16.6 /bin/terraform /bin/terraform

ENV JAVA_HOME=/opt/java/openjdk \
    PATH=/opt/java/openjdk/bin:$PATH \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/* \
    && git config --system safe.directory '*'

# Microsoft ODBC Driver 18 for pyodbc (Azure SQL and the local SQL Server stand-in).
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && curl -sSL -o /tmp/packages-microsoft-prod.deb https://packages.microsoft.com/config/debian/12/packages-microsoft-prod.deb \
    && dpkg -i /tmp/packages-microsoft-prod.deb \
    && rm /tmp/packages-microsoft-prod.deb \
    && apt-get update \
    && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18=18.7.1.1-1 unixodbc \
    && rm -rf /var/lib/apt/lists/*

# Azure CLI: `az login` for Terraform and pyodbc tokens, and the live checks. Same Microsoft signing key.
RUN echo "deb [arch=amd64 signed-by=/usr/share/keyrings/microsoft-prod.gpg] https://packages.microsoft.com/repos/azure-cli/ bookworm main" \
        > /etc/apt/sources.list.d/azure-cli.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends azure-cli=2.91.0-1~bookworm \
    && rm -rf /var/lib/apt/lists/*

# Install dependencies into /opt/venv so the bind-mounted repository does not shadow them.
WORKDIR /deps
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-install-project

# Resolve the Delta jars into the Ivy cache now, so `docker run --rm` does not download them on every run.
RUN /opt/venv/bin/python -c "from delta import configure_spark_with_delta_pip as c; \
from pyspark.sql import SparkSession as S; c(S.builder.master('local[1]')).getOrCreate().stop()"

WORKDIR /work
