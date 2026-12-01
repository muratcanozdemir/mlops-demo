FROM myoung34/github-runner:ubuntu-noble

# Toolchain baked in, so jobs don't apt-get/curl installers on every run.
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      openjdk-21-jre-headless python3-venv python3-pip unzip curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

ARG NEXTFLOW_VERSION=26.10.7
ENV NXF_HOME=/opt/nextflow
RUN curl -fsSL -o /usr/local/bin/nextflow \
      "https://github.com/nextflow-io/nextflow/releases/download/v${NEXTFLOW_VERSION}/nextflow-${NEXTFLOW_VERSION}-dist" \
 && chmod 755 /usr/local/bin/nextflow \
 && nextflow -version

COPY requirements.txt /tmp/requirements.txt
RUN python3 -m venv /opt/venv \
 && /opt/venv/bin/pip install --no-cache-dir --upgrade pip \
 && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt
ENV PATH=/opt/venv/bin:$PATH
