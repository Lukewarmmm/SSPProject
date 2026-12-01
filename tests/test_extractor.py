"""Task-1 tests: one test case per function (six functions)."""
import os

import pytest
import yaml

from secreq import extractor

INPUTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "inputs")
SAMPLE = {"id": "4.9", "title": "Ensure that COPY is used instead of ADD in Dockerfiles", "description": ""}


def fake_generate(prompts, max_new_tokens):
    """Stands in for Gemma-3-1B so the tests run without downloading the model."""
    answers = []
    for prompt in prompts:
        requirement = prompt.split("Requirement:")[-1].lower()
        element = "dockerfile" if "dockerfile" in requirement else "docker daemon"
        answers.append(f"Step 1 ... Step 2 ...\nKDE: {element}" if "step by step" in prompt else element)
    return answers


def test_load_documents_validates_and_reads(tmp_path):
    v0, v1 = (os.path.join(INPUTS, f"docker-cis-v{i}.pdf") for i in (0, 1))
    documents = extractor.load_documents(v0, v1)
    assert list(documents) == ["docker-cis-v0", "docker-cis-v1"]
    assert all("Docker" in text for text in documents.values())
    not_pdf = tmp_path / "notes.txt"
    not_pdf.write_text("hello")
    fake_pdf = tmp_path / "fake.pdf"
    fake_pdf.write_text("this is not a pdf")
    with pytest.raises(ValueError):
        extractor.load_documents(str(not_pdf), v1)
    with pytest.raises(ValueError):
        extractor.load_documents(str(fake_pdf), v1)
    with pytest.raises(FileNotFoundError):
        extractor.load_documents(str(tmp_path / "missing.pdf"), v1)


def test_build_zero_shot_prompt():
    prompt = extractor.build_zero_shot_prompt(SAMPLE)
    assert isinstance(prompt, str) and SAMPLE["title"] in prompt
    assert "Examples:" not in prompt and "step by step" not in prompt


def test_build_few_shot_prompt():
    prompt = extractor.build_few_shot_prompt(SAMPLE)
    assert isinstance(prompt, str) and SAMPLE["title"] in prompt
    assert prompt.count("Element:") >= 4 and prompt.rstrip().endswith("Element:")


def test_build_chain_of_thought_prompt():
    prompt = extractor.build_chain_of_thought_prompt(SAMPLE)
    assert isinstance(prompt, str) and SAMPLE["title"] in prompt
    assert "step by step" in prompt and "KDE:" in prompt


def test_identify_kdes_builds_nested_dictionary_and_yaml(tmp_path):
    documents = {
        "doc-a": "4.9 Ensure that COPY is used instead of ADD in Dockerfiles (Manual)\n"
                 "2.1 Ensure the logging level is set to info (Automated)\n",
        "doc-b": "4.9 Ensure that COPY is used instead of ADD in Dockerfiles (Manual)\n",
    }
    records = []
    result = extractor.identify_kdes(documents, str(tmp_path), generate=fake_generate, records=records)
    names_a = {entry["name"]: entry["requirements"] for entry in result["doc-a"].values()}
    assert names_a == {
        "dockerfile": ["Ensure that COPY is used instead of ADD in Dockerfiles"],
        "docker daemon": ["Ensure the logging level is set to info"],
    }
    assert all(key.startswith("element") for key in result["doc-a"])
    assert len(records) == 9  # 3 requirements x 3 prompt types
    for name in documents:
        with open(tmp_path / f"{name}-kdes.yaml") as handle:
            loaded = yaml.safe_load(handle)
        assert loaded == {k: dict(v) for k, v in result[name].items()}


def test_dump_llm_outputs(tmp_path):
    records = [{"llm": "Gemma-3-1B", "prompt": "P1", "prompt_type": "zero-shot", "output": "daemon"}]
    path = extractor.dump_llm_outputs(records, str(tmp_path / "llm.txt"))
    content = open(path).read()
    assert content == "*LLM Name*\nGemma-3-1B\n*Prompt Used*\nP1\n*Prompt Type*\nzero-shot\n*LLM Output*\ndaemon\n\n"
