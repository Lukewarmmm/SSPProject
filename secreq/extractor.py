"""Task-1: Extractor.

Six functions required by the project description:
  1. load_documents                 - reads two PDF documents with input validation
  2. build_zero_shot_prompt         - returns a zero-shot prompt (string)
  3. build_few_shot_prompt          - returns a few-shot prompt (string)
  4. build_chain_of_thought_prompt  - returns a chain-of-thought prompt (string)
  5. identify_kdes                  - runs Gemma-3-1B with each prompt, builds the
                                      nested KDE dictionary and saves one YAML per document
  6. dump_llm_outputs               - writes every LLM call to a TEXT file
"""
import hashlib
import json
import os
import re
from collections import Counter, OrderedDict

import yaml

from . import llm

MAX_PDF_BYTES = 50 * 1024 * 1024
PROMPT_TYPES = ("zero-shot", "few-shot", "chain-of-thought")
MAX_NEW_TOKENS = {"zero-shot": 16, "few-shot": 16, "chain-of-thought": 96}

ELEMENT_HINT = (
    "A key data element (KDE) is the single entity that a security requirement "
    "configures or protects, for example: docker daemon, container, container image, "
    "dockerfile, host, audit rule, configuration file, network, swarm, secret, volume, user."
)

_REQUIREMENT_HEADING = re.compile(
    r"^(\d+(?:\.\d+){1,2}) ((?!\d)[A-Z][^\n]{3,200}?(?:\n(?!\d+(?:\.\d+)+ )[^\n]{1,200}?){0,2}?)"
    r"\s*\((Manual|Automated|Scored|Not Scored)\)",
    re.M,
)


# --------------------------------------------------------------------------- #
# Function 1: input + validation
# --------------------------------------------------------------------------- #
def _validate_pdf_path(path):
    if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
        raise ValueError("Document path must be a non-empty string.")
    path = os.path.abspath(os.path.expanduser(str(path)))
    if not os.path.isfile(path):
        raise FileNotFoundError(f"Document not found: {path}")
    if not path.lower().endswith(".pdf"):
        raise ValueError(f"Document must be a PDF file: {path}")
    size = os.path.getsize(path)
    if size == 0:
        raise ValueError(f"Document is empty: {path}")
    if size > MAX_PDF_BYTES:
        raise ValueError(f"Document is larger than {MAX_PDF_BYTES} bytes: {path}")
    with open(path, "rb") as handle:
        if b"%PDF-" not in handle.read(1024):
            raise ValueError(f"File does not look like a PDF (missing %PDF header): {path}")
    return path


def _read_pdf_text(path):
    import logging

    from pypdf import PdfReader

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    reader = PdfReader(path)
    if reader.is_encrypted:
        raise ValueError(f"Encrypted PDFs are not supported: {path}")
    text = "\n".join((page.extract_text() or "") for page in reader.pages)
    if not text.strip():
        raise ValueError(f"No extractable text in PDF: {path}")
    return text


def load_documents(path1, path2):
    """Validate and read the two requirement documents.

    Returns an ordered dict {document_name: text}.  If the same file is given
    twice, the second entry is named '<name>-2' so two YAML files are produced.
    """
    documents = OrderedDict()
    for path in (path1, path2):
        valid = _validate_pdf_path(path)
        name = os.path.splitext(os.path.basename(valid))[0]
        if name in documents:
            name = f"{name}-2"
        documents[name] = _read_pdf_text(valid)
    return documents


# --------------------------------------------------------------------------- #
# Chunking: one chunk per requirement (the documents are ~290 pages long)
# --------------------------------------------------------------------------- #
def _clean(text):
    text = re.sub(r"\.{4,}\s*\d*", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text.replace("- runc", "-runc")


def split_into_requirements(text):
    """Split a document into requirement chunks: [{'id', 'title', 'description'}]."""
    found = OrderedDict()
    for match in _REQUIREMENT_HEADING.finditer(text):
        rule_id, title = match.group(1), _clean(match.group(2))
        entry = found.setdefault(rule_id, {"id": rule_id, "title": title, "description": ""})
        if not entry["description"]:
            tail = text[match.end(): match.end() + 2500]
            body = re.search(r"Description:\s*(.+?)(?:Rationale:|Impact:|Audit:)", tail, re.S)
            if body and "Profile Applicability" in tail[: tail.find("Description:") + 1]:
                entry["description"] = _clean(body.group(1))[:400]
    if found:
        return list(found.values())
    # Fallback for documents that do not follow the CIS layout.
    sentences = re.split(r"(?<=[.!?])\s+", _clean(text))
    picked = [s for s in sentences if re.search(r"\b(ensure|must|shall|should)\b", s, re.I)]
    return [{"id": str(i), "title": s[:300], "description": ""} for i, s in enumerate(picked[:300], 1)]


def _chunk_text(requirement):
    if isinstance(requirement, str):
        return requirement.strip()
    chunk = f"Requirement: {requirement['title']}"
    if requirement.get("description"):
        chunk += f"\nDescription: {requirement['description']}"
    return chunk


# --------------------------------------------------------------------------- #
# Functions 2-4: prompt construction
# --------------------------------------------------------------------------- #
def build_zero_shot_prompt(requirement):
    """Zero-shot prompt: task description only, no examples."""
    return (
        "You analyze security requirements documents.\n"
        f"{ELEMENT_HINT}\n\n"
        f"{_chunk_text(requirement)}\n\n"
        "Which key data element does this requirement apply to? "
        "Answer with the element name only (one to three lowercase words), nothing else."
    )


def build_few_shot_prompt(requirement):
    """Few-shot prompt: task description plus worked examples."""
    return (
        "You analyze security requirements documents.\n"
        f"{ELEMENT_HINT}\n\n"
        "Examples:\n"
        "Requirement: Ensure that the SSH daemon does not permit root login\n"
        "Element: ssh daemon\n\n"
        "Requirement: Ensure that the Kubernetes API server certificate file permissions are set to 600\n"
        "Element: configuration file\n\n"
        "Requirement: Ensure that pods do not run with the hostNetwork flag set to true\n"
        "Element: container\n\n"
        "Requirement: Ensure that base images are pulled only from an approved registry\n"
        "Element: container image\n\n"
        "Now answer for the next requirement. Reply with the element name only.\n"
        f"{_chunk_text(requirement)}\n"
        "Element:"
    )


def build_chain_of_thought_prompt(requirement):
    """Chain-of-thought prompt: asks the model to reason step by step first."""
    return (
        "You analyze security requirements documents.\n"
        f"{ELEMENT_HINT}\n\n"
        f"{_chunk_text(requirement)}\n\n"
        "Let's think step by step.\n"
        "Step 1: In one sentence, say what the requirement asks an administrator to do.\n"
        "Step 2: In one sentence, say which entity is being configured or protected.\n"
        "Step 3: On the last line write 'KDE: <element name>' using one to three lowercase words."
    )


PROMPT_BUILDERS = {
    "zero-shot": build_zero_shot_prompt,
    "few-shot": build_few_shot_prompt,
    "chain-of-thought": build_chain_of_thought_prompt,
}


# --------------------------------------------------------------------------- #
# Function 5: run the LLM and build the nested dictionary + YAML files
# --------------------------------------------------------------------------- #
def parse_element_name(raw_output, prompt_type="zero-shot"):
    """Turn a raw LLM answer into a normalized element name."""
    text = (raw_output or "").replace("*", "").replace("`", "").strip()
    marker = re.findall(r"(?:KDE|Element)\s*:\s*([^\n]+)", text, re.I)
    if marker:
        text = marker[-1]
    else:
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if not lines:
            return "unspecified"
        text = lines[-1] if prompt_type == "chain-of-thought" else lines[0]
    text = re.sub(r"[<>\"'()\[\]]", " ", text.lower())
    text = re.split(r"[.;:,\n]| - ", text)[0]
    text = re.sub(r"^(the|a|an)\s+", "", re.sub(r"\s+", " ", text).strip())
    words = text.split()[:4]
    return " ".join(words) if words else "unspecified"


class LLMCache:
    """Tiny JSON cache so the same prompt is never sent to Gemma twice."""

    def __init__(self, path=None):
        self.path, self.data = path, {}
        if path and os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as handle:
                    self.data = json.load(handle)
            except (OSError, ValueError):
                self.data = {}

    @staticmethod
    def key(prompt):
        return hashlib.sha256(f"{llm.MODEL_ID}\n{prompt}".encode("utf-8")).hexdigest()

    def save(self):
        if self.path:
            os.makedirs(os.path.dirname(os.path.abspath(self.path)), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, indent=0, sort_keys=True)


def identify_kdes(documents, output_dir=".", generate=None, cache=None, records=None):
    """Use every prompt type with Gemma-3-1B to identify the KDEs of each document.

    documents : {document_name: text} (output of load_documents)
    generate  : callable(prompts, max_new_tokens) -> list[str]; defaults to Gemma-3-1B
    records   : optional list that receives one entry per LLM call (for dump_llm_outputs)

    Returns {document_name: nested_dict} where nested_dict looks like
        {"element1": {"name": ..., "requirements": [...]}, ...}
    and writes '<document_name>-kdes.yaml' into output_dir for each document.
    """
    generate = generate or llm.gemma_generate
    cache = cache if cache is not None else LLMCache()
    records = records if records is not None else []
    per_document = {name: split_into_requirements(text) for name, text in documents.items()}

    pending, limits = OrderedDict(), {}
    for requirements in per_document.values():
        for requirement in requirements:
            for prompt_type in PROMPT_TYPES:
                prompt = PROMPT_BUILDERS[prompt_type](requirement)
                if LLMCache.key(prompt) not in cache.data:
                    pending[prompt] = None
                    limits[prompt] = MAX_NEW_TOKENS[prompt_type]
    if pending:
        prompts = list(pending)
        print(f"Running {llm.LLM_NAME} on {len(prompts)} prompts ...", flush=True)
        for start in range(0, len(prompts), 30):
            batch = prompts[start:start + 30]
            outputs = generate(batch, [limits[p] for p in batch])
            for prompt, output in zip(batch, outputs):
                cache.data[LLMCache.key(prompt)] = output
            cache.save()
            print(f"  {min(start + 30, len(prompts))}/{len(prompts)} prompts answered", flush=True)

    results = OrderedDict()
    os.makedirs(output_dir, exist_ok=True)
    for name, requirements in per_document.items():
        grouped = OrderedDict()
        for requirement in requirements:
            votes = []
            for prompt_type in PROMPT_TYPES:
                prompt = PROMPT_BUILDERS[prompt_type](requirement)
                output = cache.data[LLMCache.key(prompt)]
                votes.append(parse_element_name(output, prompt_type))
                records.append({"document": name, "llm": llm.LLM_NAME, "prompt": prompt,
                                "prompt_type": prompt_type, "output": output})
            element, count = Counter(votes).most_common(1)[0]
            if count == 1:  # no agreement: prefer few-shot, the most format-stable prompt
                element = votes[1] if votes[1] != "unspecified" else votes[0]
            grouped.setdefault(element, [])
            if requirement["title"] not in grouped[element]:
                grouped[element].append(requirement["title"])
        nested = OrderedDict()
        for index, (element, reqs) in enumerate(sorted(grouped.items()), 1):
            nested[f"element{index}"] = {"name": element, "requirements": reqs}
        results[name] = nested
        with open(os.path.join(output_dir, f"{name}-kdes.yaml"), "w", encoding="utf-8") as handle:
            yaml.safe_dump({k: dict(v) for k, v in nested.items()}, handle, sort_keys=False,
                           default_flow_style=False, allow_unicode=True, width=1000)
    return results


# --------------------------------------------------------------------------- #
# Function 6: dump all LLM outputs
# --------------------------------------------------------------------------- #
def dump_llm_outputs(records, output_path):
    """Write every LLM call (name, prompt, prompt type, output) to a TEXT file."""
    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as handle:
        for record in records:
            handle.write("*LLM Name*\n" + record["llm"] + "\n")
            handle.write("*Prompt Used*\n" + record["prompt"] + "\n")
            handle.write("*Prompt Type*\n" + record["prompt_type"] + "\n")
            handle.write("*LLM Output*\n" + record["output"] + "\n\n")
    return output_path
