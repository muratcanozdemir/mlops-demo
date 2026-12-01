FROM myoung34/github-runner:ubuntu-noble

# Toolchain baked in, so jobs don't apt-get/curl installers on every run.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      openjdk-21-jre-headless python3 curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

ARG NEXTFLOW_VERSION=26.10.7
ENV NXF_HOME=/opt/nextflow
RUN curl -fsSL -o /usr/local/bin/nextflow \
      "https://github.com/nextflow-io/nextflow/releases/download/v${NEXTFLOW_VERSION}/nextflow-${NEXTFLOW_VERSION}-dist" \
 && chmod 755 /usr/local/bin/nextflow \
 && nextflow -version

# Python deps from pyproject.toml + uv.lock into /opt/venv. The same env vars let the
# workflow's `uv sync --frozen` reuse that venv (a no-op unless the lockfile changed).
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /usr/local/bin/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock .python-version /tmp/project/
RUN cd /tmp/project \
 && uv sync --frozen --no-dev --no-install-project \
 && rm -rf /root/.cache/uv
ENV PATH=/opt/venv/bin:$PATH
