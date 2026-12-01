# Job image for Slurm: the pipeline's locked Python env + code. Build from the repo root:
#   docker build -t mlops-train:latest -f infra/slurm/examples/Dockerfile .
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1

WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project && rm -rf /root/.cache/uv

COPY src ./src
COPY params.yaml ./
COPY infra/slurm/examples/train-job.sh ./train-job.sh
ENV PATH=/opt/venv/bin:$PATH
