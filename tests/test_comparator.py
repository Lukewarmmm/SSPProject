"""Task-2 tests: one test case per function (three functions)."""
import pytest
import yaml

from secreq import comparator

KDES_A = {"element1": {"name": "container", "requirements": ["r1", "r2"]},
          "element2": {"name": "docker daemon", "requirements": ["r3"]}}
KDES_B = {"element1": {"name": "container", "requirements": ["r1", "rX"]},
          "element2": {"name": "swarm", "requirements": ["r9"]}}


def _write(tmp_path, name, data):
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data))
    return str(path)


def test_load_kde_yaml_files(tmp_path):
    first, second = comparator.load_kde_yaml_files(_write(tmp_path, "a.yaml", KDES_A),
                                                   _write(tmp_path, "b.yaml", KDES_B))
    assert first == {"container": ["r1", "r2"], "docker daemon": ["r3"]}
    assert second == {"container": ["r1", "rX"], "swarm": ["r9"]}
    with pytest.raises(ValueError):
        comparator.load_kde_yaml_files(_write(tmp_path, "bad.yaml", {"element1": {"requirements": []}}),
                                       _write(tmp_path, "b2.yaml", KDES_B))


def test_compare_element_names(tmp_path):
    first = {"container": ["r1"], "docker daemon": ["r3"]}
    second = {"container": ["r1"], "swarm": ["r9"]}
    out = tmp_path / "names.txt"
    assert comparator.compare_element_names(first, second, str(out)) == ["docker daemon", "swarm"]
    assert out.read_text() == "docker daemon\nswarm\n"
    assert comparator.compare_element_names(first, first, str(out)) == []
    assert out.read_text().strip() == "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES"


def test_compare_element_requirements(tmp_path):
    first = {"container": ["r1", "r2"], "docker daemon": ["r3"]}
    second = {"container": ["r1", "rX"], "swarm": ["r9"]}
    out = tmp_path / "reqs.txt"
    different = comparator.compare_element_requirements(first, second, str(out))
    assert different == [("container", "r2"), ("container", "rX"), ("docker daemon", "r3"), ("swarm", "r9")]
    assert out.read_text().splitlines()[0] == "container,r2"
    assert comparator.compare_element_requirements(first, first, str(out)) == []
    assert out.read_text().strip() == "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"
