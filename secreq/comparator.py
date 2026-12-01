"""Task-2: Comparator (three functions)."""
import os

import yaml

NO_NAME_DIFF = "NO DIFFERENCES IN REGARDS TO ELEMENT NAMES"
NO_REQ_DIFF = "NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS"


def _load_one(path):
    if not os.path.isfile(path):
        raise FileNotFoundError(f"YAML file not found: {path}")
    if not str(path).lower().endswith((".yaml", ".yml")):
        raise ValueError(f"Expected a YAML file: {path}")
    with open(path, encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    if not isinstance(data, dict):
        raise ValueError(f"YAML root must be a mapping: {path}")
    elements = {}
    for key, value in data.items():
        if not isinstance(value, dict) or "name" not in value:
            raise ValueError(f"Element '{key}' in {path} needs a 'name' field.")
        requirements = value.get("requirements") or []
        if not isinstance(requirements, list):
            raise ValueError(f"'requirements' of '{key}' in {path} must be a list.")
        name = str(value["name"]).strip().lower()
        elements.setdefault(name, [])
        elements[name] += [str(r).strip() for r in requirements if str(r).strip() not in elements[name]]
    return elements


def load_kde_yaml_files(yaml_path1, yaml_path2):
    """Function 1: read the two YAML files from Task-1 -> ({name: [reqs]}, {name: [reqs]})."""
    return _load_one(yaml_path1), _load_one(yaml_path2)


def _write_lines(path, lines):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def compare_element_names(kdes1, kdes2, output_path):
    """Function 2: element names that appear in only one of the two YAML files."""
    different = sorted(set(kdes1) ^ set(kdes2))
    _write_lines(output_path, different or [NO_NAME_DIFF])
    return different


def compare_element_requirements(kdes1, kdes2, output_path):
    """Function 3: (NAME, REQU) tuples for requirements that differ between the files."""
    different = []
    for name in sorted(set(kdes1) | set(kdes2)):
        first, second = kdes1.get(name, []), kdes2.get(name, [])
        for requirement in first + second:
            if (requirement not in first or requirement not in second) and (name, requirement) not in different:
                different.append((name, requirement))
    _write_lines(output_path, [f"{n},{r}" for n, r in different] or [NO_REQ_DIFF])
    return different
