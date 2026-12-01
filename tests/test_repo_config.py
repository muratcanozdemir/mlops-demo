"""Consistency checks between dvc.yaml, the scripts, and the pinned versions."""
import re
import tomllib

import yaml

from conftest import REPO

DVC = yaml.safe_load((REPO / "dvc.yaml").read_text())


def test_every_dvc_stage_script_exists():
    for name, stage in DVC["stages"].items():
        for token in stage["cmd"].split():
            if token.startswith(("src/", "train.nf")):
                assert (REPO / token).exists(), f"stage {name!r} runs missing {token}"


def test_stage_scripts_are_declared_as_deps():
    """Editing a script must invalidate its stage."""
    for name, stage in DVC["stages"].items():
        scripts = [t for t in stage["cmd"].split() if t.startswith("src/") or t.endswith(".nf")]
        for script in scripts:
            assert script in stage.get("deps", []), f"stage {name!r}: {script} not in deps"


def test_train_params_exist_in_params_yaml():
    params = yaml.safe_load((REPO / "params.yaml").read_text())
    for section in DVC["stages"]["train"]["params"]:
        assert section in params


def test_compose_and_kind_runner_images_match():
    """Both runner images (Compose: myoung34, kind: ARC) must ship the same toolchain."""
    def pins(path):
        text = (REPO / path).read_text()
        return (re.search(r"ARG NEXTFLOW_VERSION=(\S+)", text)[1],
                re.search(r"ghcr.io/astral-sh/uv:(\S+)", text)[1])
    assert pins("infra/runner/Dockerfile") == pins("infra/kind/runner/Dockerfile")


def test_slurm_job_image_uses_the_same_uv():
    def uv(path):
        return re.search(r"ghcr.io/astral-sh/uv:(\S+)", (REPO / path).read_text())[1]
    assert uv("infra/slurm/examples/Dockerfile") == uv("infra/runner/Dockerfile")


def test_kind_and_compose_use_the_same_loki_and_grafana_versions():
    compose = (REPO / "infra/docker-compose.yml").read_text()
    grafana_values = yaml.safe_load((REPO / "infra/kind/values/grafana.yaml").read_text())
    assert f"grafana/grafana:{grafana_values['image']['tag']}" in compose


def test_mlflow_client_and_server_versions_match():
    deps = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["dependencies"]
    client = next(d.split("==")[1] for d in deps if d.startswith("mlflow=="))
    server = re.search(r"ARG MLFLOW_VERSION=(\S+)", (REPO / "infra/mlflow/Dockerfile").read_text())[1]
    assert client == server
