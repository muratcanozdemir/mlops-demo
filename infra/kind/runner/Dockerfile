# ARC runner image for the kind cluster: GitHub's actions-runner + the pipeline toolchain.
# Keep NEXTFLOW_VERSION / uv in step with infra/runner/Dockerfile (Compose runner).
FROM ghcr.io/actions/actions-runner:2.338.2

USER root
RUN apt-get update \
 && apt-get install -y --no-install-recommends openjdk-21-jre-headless \
 && rm -rf /var/lib/apt/lists/*

ARG NEXTFLOW_VERSION=26.10.7
ENV NXF_HOME=/opt/nextflow
RUN curl -fsSL -o /usr/local/bin/nextflow \
      "https://github.com/nextflow-io/nextflow/releases/download/v${NEXTFLOW_VERSION}/nextflow-${NEXTFLOW_VERSION}-dist" \
 && chmod 755 /usr/local/bin/nextflow \
 && nextflow -version

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /uvx /usr/local/bin/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON=python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock .python-version /tmp/project/
RUN cd /tmp/project \
 && uv sync --frozen --no-dev --no-install-project \
 && rm -rf /root/.cache/uv /tmp/project \
 # jobs run as `runner` and may `uv sync` / let Nextflow write its home
 && chown -R runner:runner /opt/venv /opt/nextflow
ENV PATH=/opt/venv/bin:$PATH

USER runner
