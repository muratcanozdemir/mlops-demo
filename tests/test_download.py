"""download.py with kagglehub stubbed out (no network, no credentials)."""
import importlib.util
from pathlib import Path

import pytest

from conftest import SRC


@pytest.fixture
def download(monkeypatch, tmp_path):
    """Import src/download.py fresh, run it from tmp_path, and stub the Kaggle fetch.
    Returns (module, set_files) where set_files(dict name->content) defines the 'dataset'."""
    monkeypatch.chdir(tmp_path)
    spec = importlib.util.spec_from_file_location("download", SRC / "download.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    files: dict[str, str] = {}
    calls = []

    def fake_dataset_download(handle, path=None, *, force_download=False, output_dir=None):
        calls.append({"handle": handle, "force_download": force_download})
        for name, content in files.items():
            (Path(output_dir) / name).parent.mkdir(parents=True, exist_ok=True)
            (Path(output_dir) / name).write_text(content)
        return output_dir

    monkeypatch.setattr(module.kagglehub, "dataset_download", fake_dataset_download)
    module.calls = calls
    return module, files.update


def test_copies_upstream_csv_to_stable_name(download, tmp_path):
    module, set_files = download
    set_files({"Student Depression Dataset.csv": "id,Depression\n1,0\n"})

    module.main()

    assert (tmp_path / "data/raw/student_depression_dataset.csv").read_text() == "id,Depression\n1,0\n"
    assert module.calls == [{"handle": "hopesb/student-depression-dataset", "force_download": True}]


def test_replaces_stale_raw_dir(download, tmp_path):
    module, set_files = download
    set_files({"data.csv": "new\n"})
    stale = tmp_path / "data/raw/old-download.zip"
    stale.parent.mkdir(parents=True)
    stale.write_text("stale")

    module.main()

    assert sorted(p.name for p in (tmp_path / "data/raw").iterdir()) == ["student_depression_dataset.csv"]


def test_refuses_ambiguous_dataset(download, tmp_path):
    module, set_files = download
    set_files({"a.csv": "a\n", "nested/b.csv": "b\n"})

    with pytest.raises(SystemExit, match="exactly one CSV"):
        module.main()
    assert not (tmp_path / "data/raw").exists()


def test_dataset_is_configurable(monkeypatch, tmp_path):
    monkeypatch.setenv("KAGGLE_DATASET", "someone/mirror")
    spec = importlib.util.spec_from_file_location("download_cfg", SRC / "download.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert module.DATASET == "someone/mirror"
