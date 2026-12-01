"""Task-3: Executor (four functions)."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

from .comparator import NO_NAME_DIFF, NO_REQ_DIFF

NO_DIFFERENCES = "NO DIFFERENCES FOUND"
NO_MAPPING = "NO MAPPING FOUND"
RAW_COLUMNS = ["FilePath", "DefaultSeverity", "RULEID", "Line", "Message"]
CSV_COLUMNS = ["FilePath", "DefaultSeverity", "RULEID", "COUNT"]

# CIS Docker Benchmark recommendations that concern Dockerfiles (section 4 and
# the Dockerfile-visible parts of section 5) mapped to Hadolint rules.
# Each entry: (CIS topic, regex over the difference text, Hadolint rules)
CIS_TO_HADOLINT = [
    ("4.1 user for the container", r"user for the container|non-?root user|run(ning)? as root", ["DL3002"]),
    ("4.2 trusted base images", r"trusted base image|base image", ["DL3006", "DL3007", "DL3026"]),
    ("4.3 unnecessary packages", r"unnecessary packages", ["DL3015", "DL3040"]),
    ("4.6 HEALTHCHECK", r"healthcheck|health check", ["DL3012", "DL3057"]),
    ("4.7 update instructions", r"update instructions", ["DL3005", "DL3009"]),
    ("4.9 COPY instead of ADD", r"\bcopy\b.*\badd\b|\badd\b.*\bcopy\b", ["DL3020"]),
    ("4.11 verified packages", r"verified packages", ["DL3008", "DL3013", "DL3016", "DL3018", "DL3028"]),
    ("5.x sudo / privilege escalation in images", r"\bsudo\b", ["DL3004"]),
    ("5.x ports exposed by the image", r"privileged ports|ports? .*(mapped|exposed|open)", ["DL3011"]),
]
DEFAULT_IGNORED_RULES = {"DL3057"}  # off by default in Hadolint; enabled when mapped


def load_difference_files(name_diff_path, requirement_diff_path):
    """Function 1: read the two TEXT files produced by Task-2."""
    contents = []
    for path in (name_diff_path, requirement_diff_path):
        if not os.path.isfile(path):
            raise FileNotFoundError(f"Difference file not found: {path}")
        with open(path, encoding="utf-8") as handle:
            contents.append(handle.read().strip())
    return contents[0], contents[1]


def map_differences_to_rules(name_diff_text, requirement_diff_text, output_path):
    """Function 2: decide which Hadolint rules correspond to the differences.

    Writes NO DIFFERENCES FOUND, NO MAPPING FOUND, or one Hadolint rule per line.
    """
    names = "" if name_diff_text.strip() in ("", NO_NAME_DIFF) else name_diff_text
    requirements = "" if requirement_diff_text.strip() in ("", NO_REQ_DIFF) else requirement_diff_text
    if not names and not requirements:
        lines = [NO_DIFFERENCES]
    else:
        # Match on the requirement wording; element names alone are too coarse to pick a rule.
        text = (requirements or names).lower()
        rules = []
        for _topic, pattern, mapped in CIS_TO_HADOLINT:
            if any(re.search(pattern, line) for line in text.splitlines()):
                rules += [rule for rule in mapped if rule not in rules]
        lines = sorted(rules) or [NO_MAPPING]
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")
    return lines


def _collect_dockerfiles(path, workdir):
    path = os.path.abspath(os.path.expanduser(path))
    if os.path.isfile(path) and zipfile.is_zipfile(path):
        root = os.path.realpath(workdir)
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():  # refuse zip-slip paths
                target = os.path.realpath(os.path.join(root, member.filename))
                if target != root and not target.startswith(root + os.sep):
                    raise ValueError(f"Unsafe path in zip archive: {member.filename}")
            archive.extractall(root)
        base = root
    elif os.path.isdir(path):
        base = path
    elif os.path.isfile(path):
        return [path], os.path.dirname(path)
    else:
        raise FileNotFoundError(f"Dockerfile dataset not found: {path}")
    files = []
    for folder, _dirs, names in os.walk(base):
        if "__MACOSX" in folder:
            continue
        files += [os.path.join(folder, n) for n in names if not n.startswith(".")]
    return sorted(files), base


def _scan_batch(command, batch):
    done = subprocess.run(command + batch, capture_output=True, text=True)
    try:
        return json.loads(done.stdout or "[]")
    except ValueError:
        findings = []
        for single in batch:  # isolate a file Hadolint cannot handle
            one = subprocess.run(command + [single], capture_output=True, text=True)
            try:
                findings += json.loads(one.stdout or "[]")
            except ValueError:
                continue
        return findings


def run_hadolint(dockerfiles_path, rules_file, hadolint_binary="hadolint", max_files=None, workers=None):
    """Function 3: run Hadolint on the Dockerfile dataset.

    If rules_file only holds NO DIFFERENCES FOUND / NO MAPPING FOUND every rule
    is used, otherwise only the rules listed in the file.  Returns a DataFrame.
    The dataset has ~400,000 Dockerfiles, so batches are scanned in parallel.
    """
    with open(rules_file, encoding="utf-8") as handle:
        lines = [line.strip() for line in handle if line.strip()]
    selected = [l for l in lines if re.fullmatch(r"(DL|SC)\d{4}", l)]
    run_all = not selected or lines[0] in (NO_DIFFERENCES, NO_MAPPING)
    binary = shutil.which(hadolint_binary) or hadolint_binary
    if not (shutil.which(hadolint_binary) or os.path.isfile(hadolint_binary)):
        raise FileNotFoundError("Hadolint is not installed or not on PATH (https://github.com/hadolint/hadolint).")
    rows, texts = [], {}
    with tempfile.TemporaryDirectory() as workdir:
        files, base = _collect_dockerfiles(dockerfiles_path, workdir)
        if max_files:
            files = files[:max_files]
        command = [binary, "--no-fail", "--no-color", "--format", "json"]
        if not run_all:
            for rule in selected:
                if rule in DEFAULT_IGNORED_RULES:
                    command += ["--info", rule]
        batches = [files[start:start + 200] for start in range(0, len(files), 200)]
        with ThreadPoolExecutor(max_workers=workers or os.cpu_count() or 4) as pool:
            for number, findings in enumerate(pool.map(lambda b: _scan_batch(command, b), batches), 1):
                for finding in findings:
                    code = finding.get("code", "")
                    if not run_all and code not in selected:
                        continue
                    message = finding.get("message", "")
                    rows.append((os.path.relpath(finding.get("file", ""), base),
                                 texts.setdefault(finding.get("level", ""), finding.get("level", "")),
                                 texts.setdefault(code, code), finding.get("line", 0),
                                 texts.setdefault(message, message)))
                if len(batches) > 5 and (number % 50 == 0 or number == len(batches)):
                    print(f"  [hadolint] {min(number * 200, len(files))}/{len(files)} files scanned", flush=True)
    return pd.DataFrame(rows, columns=RAW_COLUMNS)


def write_results_csv(dataframe, output_path):
    """Function 4: aggregate the scan results into FilePath, DefaultSeverity, RULEID, COUNT."""
    if dataframe.empty:
        summary = pd.DataFrame(columns=CSV_COLUMNS)
    else:
        summary = (dataframe.groupby(["FilePath", "DefaultSeverity", "RULEID"]).size()
                   .reset_index(name="COUNT").sort_values(["FilePath", "RULEID"]))
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    summary.to_csv(output_path, index=False, columns=CSV_COLUMNS)
    return output_path
