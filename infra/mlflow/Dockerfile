FROM python:3.12-slim

# Keep in sync with mlflow in /requirements.txt (client and server versions should match).
ARG MLFLOW_VERSION=3.18.0
RUN pip install --no-cache-dir "mlflow==${MLFLOW_VERSION}" "psycopg[binary]" boto3

EXPOSE 5000
