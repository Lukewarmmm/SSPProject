"""Task-3 tests: one test case per function (four functions)."""
import json
import os
import stat
import sys

import pandas as pd
import pytest

from secreq import executor


def test_load_difference_files(tmp_path):
    names, reqs = tmp_path / "names.txt", tmp_path / "reqs.txt"
    names.write_text("dockerfile\n")
    reqs.write_text("dockerfile,Ensure that COPY is used instead of ADD in Dockerfiles\n")
    assert executor.load_difference_files(str(names), str(reqs)) == (
        "dockerfile", "dockerfile,Ensure that COPY is used instead of ADD in Dockerfiles")
    with pytest.raises(FileNotFoundError):
        executor.load_difference_files(str(tmp_path / "missing.txt"), str(reqs))


def test_map_differences_to_rules(tmp_path):
    out = tmp_path / "rules.txt"
    none = executor.map_differences_to_rules("NO DIFFERENCES IN REGARDS TO ELEMENT NAMES",
                                             "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS", str(out))
    assert none == ["NO DIFFERENCES FOUND"] and out.read_text().strip() == "NO DIFFERENCES FOUND"
    unmapped = executor.map_differences_to_rules("swarm", "swarm,Ensure swarm manager is run in auto-lock mode",
                                                 str(out))
    assert unmapped == ["NO MAPPING FOUND"]
    mapped = executor.map_differences_to_rules(
        "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES",
        "container image,Ensure that COPY is used instead of ADD in images\n"
        "container image,Ensure that HEALTHCHECK instructions have been added to container images", str(out))
    assert mapped == ["DL3012", "DL3020", "DL3057"]
    assert out.read_text().split() == mapped


def _fake_hadolint(tmp_path):
    """A stand-in hadolint executable that reports DL3020 and DL3006 for every file."""
    script = tmp_path / "fake_hadolint.py"
    script.write_text(
        "import json, sys\n"
        "files = [a for a in sys.argv[1:] if not a.startswith('-') and a not in ('json',)"
        " and not a.startswith('DL')]\n"
        "print(json.dumps([{'file': f, 'code': c, 'level': l, 'line': 1, 'message': 'm'}"
        " for f in files for c, l in (('DL3020', 'error'), ('DL3006', 'warning'))]))\n")
    launcher = tmp_path / "fake-hadolint"
    launcher.write_text(f"#!/bin/sh\nexec '{sys.executable}' '{script}' \"$@\"\n")
    launcher.chmod(launcher.stat().st_mode | stat.S_IEXEC)
    return str(launcher)


@pytest.mark.skipif(os.name == "nt", reason="uses a POSIX shell launcher")
def test_run_hadolint(tmp_path):
    dataset = tmp_path / "dockerfiles"
    dataset.mkdir()
    (dataset / "Dockerfile").write_text("FROM ubuntu\nADD . /app\n")
    hadolint = _fake_hadolint(tmp_path)
    rules = tmp_path / "rules.txt"

    rules.write_text("NO MAPPING FOUND\n")  # -> every rule
    everything = executor.run_hadolint(str(dataset), str(rules), hadolint)
    assert isinstance(everything, pd.DataFrame)
    assert sorted(everything["RULEID"]) == ["DL3006", "DL3020"]
    assert list(everything["FilePath"].unique()) == ["Dockerfile"]

    rules.write_text("DL3020\n")  # -> only the listed rule
    selected = executor.run_hadolint(str(dataset), str(rules), hadolint)
    assert list(selected["RULEID"]) == ["DL3020"] and list(selected["DefaultSeverity"]) == ["error"]


def test_write_results_csv(tmp_path):
    frame = pd.DataFrame([
        {"FilePath": "a/Dockerfile", "DefaultSeverity": "error", "RULEID": "DL3020", "Line": 2, "Message": "m"},
        {"FilePath": "a/Dockerfile", "DefaultSeverity": "error", "RULEID": "DL3020", "Line": 5, "Message": "m"},
        {"FilePath": "b/Dockerfile", "DefaultSeverity": "warning", "RULEID": "DL3006", "Line": 1, "Message": "m"},
    ])
    path = executor.write_results_csv(frame, str(tmp_path / "out.csv"))
    result = pd.read_csv(path)
    assert list(result.columns) == ["FilePath", "DefaultSeverity", "RULEID", "COUNT"]
    assert result.values.tolist() == [["a/Dockerfile", "error", "DL3020", 2],
                                      ["b/Dockerfile", "warning", "DL3006", 1]]
