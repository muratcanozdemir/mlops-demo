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


def test_mlflow_client_and_server_versions_match():
    deps = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]["dependencies"]
    client = next(d.split("==")[1] for d in deps if d.startswith("mlflow=="))
    server = re.search(r"ARG MLFLOW_VERSION=(\S+)", (REPO / "infra/mlflow/Dockerfile").read_text())[1]
    assert client == server
