# Security Requirements Change Detector

COMP 5700/6700 Secure Software Process, Fall 2026 — class project.

The tool takes two versions of a security requirements document (CIS Docker Benchmark PDFs),
extracts their key data elements (KDEs) with an LLM, reports what changed between the two
documents, and runs the Hadolint static analysis tool with the rules that match those changes.

## Team

| Name | Banner ID | Auburn email |
|---|---|---|
| Lukas Yi | 904228515 | lcy0008 |

## LLM used for Task-1

**Gemma-3-1B** (`google/gemma-3-1b-it`), run locally through Hugging Face `transformers`.

## Setup

```
python3 -m venv comp5700-venv
source comp5700-venv/bin/activate
pip install -r requirements.txt
hf auth login            # Gemma is a gated model: accept its license on Hugging Face first
brew install hadolint    # or download a release from https://github.com/hadolint/hadolint
```

## Running

With the binary (inside the activated virtual environment):

```
./dist/secreq inputs/docker-cis-v0.pdf inputs/docker-cis-v1.pdf --dockerfiles dockerfiles.zip
```

or from source:

```
python main.py inputs/docker-cis-v0.pdf inputs/docker-cis-v1.pdf --dockerfiles dockerfiles.zip
```

`--dockerfiles` accepts the zip file, an unpacked folder, or a single Dockerfile. Useful options:
`--max-files N` (scan only the first N Dockerfiles), `--no-cache` (re-run Gemma instead of reusing
`outputs/llm-cache.json`), `--hadolint PATH`.

The binary bundles the pipeline and its light dependencies. For the Gemma step it calls the Python
interpreter of the active virtual environment, which provides `torch` and `transformers`.
Rebuild it with `./build_binary.sh`. The binary in `dist/` is built for macOS (Apple Silicon); the
GitHub Action also builds a Linux binary and uploads it as the `secreq-linux` artifact.

## Outputs

Each run writes to `outputs/<doc1>__<doc2>/`:

| File | Task | Content |
|---|---|---|
| `<doc>-kdes.yaml` (two files) | 1 | KDEs of each document: `elementN -> name, requirements` |
| `llm-outputs.txt` | 1 | every LLM call: LLM name, prompt, prompt type, output |
| `kde-name-differences.txt` | 2 | element names that differ, or `NO DIFFERENCES IN REGARDS TO ELEMENT NAMES` |
| `kde-requirement-differences.txt` | 2 | `NAME,REQU` tuples that differ, or `NO DIFFERENCES IN REGARDS TO ELEMENT REQUIREMENTS` |
| `hadolint-rules.txt` | 3 | `NO DIFFERENCES FOUND`, `NO MAPPING FOUND`, or the mapped Hadolint rules |
| `hadolint-results.csv` | 3 | `FilePath, DefaultSeverity, RULEID, COUNT` |

## Code layout

| Path | Content |
|---|---|
| `secreq/extractor.py` | Task-1: `load_documents`, `build_zero_shot_prompt`, `build_few_shot_prompt`, `build_chain_of_thought_prompt`, `identify_kdes`, `dump_llm_outputs` |
| `secreq/comparator.py` | Task-2: `load_kde_yaml_files`, `compare_element_names`, `compare_element_requirements` |
| `secreq/executor.py` | Task-3: `load_difference_files`, `map_differences_to_rules`, `run_hadolint`, `write_results_csv` |
| `secreq/llm.py` | Gemma-3-1B loading and generation |
| `tests/` | one test case per function (13 tests) |
| `PROMPT.md` | the zero-shot, few-shot and chain-of-thought prompts |
| `.github/workflows/tests.yml` | GitHub Action that runs all test cases |
| `research-project/` | COMP 6700 research project: the eight deliverable text files, plus each tool's answers in `raw/` |

## Tests

```
python -m pytest -v tests
```

The GitHub Action runs every test on each push and pull request, so the commits a user receives
with `git pull` are always tested; the logs are under the repository's **Actions** tab. To also run
the tests locally right after every `git pull`, enable the bundled hook once:

```
git config core.hooksPath hooks
```

## How it works

1. **Extractor.** Each PDF is validated (path, extension, size, PDF header, extractable text) and
   split into one chunk per requirement. Every chunk is sent to Gemma-3-1B with the zero-shot,
   few-shot and chain-of-thought prompts. The three answers are normalized and the majority
   answer becomes the requirement's KDE.
2. **Comparator.** The two YAML files are compared by element name and by the requirements
   listed under each element.
3. **Executor.** Differences that concern Dockerfiles are mapped to Hadolint rules
   (`CIS_TO_HADOLINT` in `secreq/executor.py`). Hadolint then runs on the Dockerfile dataset
   with those rules, or with all rules when there is no difference or no mapping.

## Generative AI acknowledgement

Claude, a language model developed by Anthropic, was utilized to build the project structure and 
in the preparation of this assignment. 
