"""Gemma-3-1B wrapper.

The model is loaded lazily so that the comparator, the executor and the test
suite never need torch/transformers.  When the program runs as a PyInstaller
binary, generation is delegated to the Python interpreter of the active
virtual environment (the one that has requirements.txt installed).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

MODEL_ID = "google/gemma-3-1b-it"
LLM_NAME = "Gemma-3-1B (google/gemma-3-1b-it)"

_STATE = {}


def _load():
    if "model" in _STATE:
        return _STATE["tokenizer"], _STATE["model"], _STATE["device"]
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    device = os.environ.get("SSP_DEVICE")
    if not device:
        if torch.cuda.is_available():
            device = "cuda"
        elif getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
            device = "mps"
        else:
            device = "cpu"
    tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)
    model = AutoModelForCausalLM.from_pretrained(MODEL_ID, torch_dtype=torch.float32)
    model.to(device)
    model.eval()
    _STATE.update(tokenizer=tokenizer, model=model, device=device)
    return tokenizer, model, device


def _generate_in_process(prompts, max_new_tokens):
    import torch

    tokenizer, model, device = _load()
    outputs = []
    for index, (prompt, limit) in enumerate(zip(prompts, max_new_tokens), 1):
        messages = [{"role": "user", "content": prompt}]
        inputs = tokenizer.apply_chat_template(
            messages, add_generation_prompt=True, return_tensors="pt", return_dict=True
        ).to(device)
        with torch.no_grad():
            generated = model.generate(**inputs, max_new_tokens=limit, do_sample=False)
        new_tokens = generated[0][inputs["input_ids"].shape[1]:]
        outputs.append(tokenizer.decode(new_tokens, skip_special_tokens=True).strip())
        if index % 10 == 0 or index == len(prompts):
            print(f"  [gemma] {index}/{len(prompts)} prompts done", flush=True)
    return outputs


def _venv_python():
    venv = os.environ.get("VIRTUAL_ENV")
    candidates = []
    if venv:
        candidates += [os.path.join(venv, "bin", "python"), os.path.join(venv, "Scripts", "python.exe")]
    candidates += [shutil.which("python3"), shutil.which("python")]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    raise RuntimeError(
        "No Python interpreter found. Activate the virtual environment that has "
        "requirements.txt installed before running the binary."
    )


def _generate_via_venv(prompts, max_new_tokens):
    """Used by the frozen binary: run this same file with the venv's Python."""
    worker_source = os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(__file__)), "secreq", "llm.py")
    if not os.path.exists(worker_source):
        worker_source = os.path.abspath(__file__)
    with tempfile.TemporaryDirectory() as tmp:
        job, result = os.path.join(tmp, "job.json"), os.path.join(tmp, "result.json")
        with open(job, "w", encoding="utf-8") as handle:
            json.dump({"prompts": prompts, "max_new_tokens": max_new_tokens}, handle)
        subprocess.run([_venv_python(), worker_source, job, result], check=True)
        with open(result, encoding="utf-8") as handle:
            return json.load(handle)


def gemma_generate(prompts, max_new_tokens):
    """Run Gemma-3-1B greedily on each prompt; returns one string per prompt."""
    prompts = list(prompts)
    if isinstance(max_new_tokens, int):
        max_new_tokens = [max_new_tokens] * len(prompts)
    if not prompts:
        return []
    if getattr(sys, "frozen", False):
        return _generate_via_venv(prompts, list(max_new_tokens))
    return _generate_in_process(prompts, list(max_new_tokens))


if __name__ == "__main__":  # worker mode: python llm.py job.json result.json
    with open(sys.argv[1], encoding="utf-8") as handle:
        _job = json.load(handle)
    _out = _generate_in_process(_job["prompts"], _job["max_new_tokens"])
    with open(sys.argv[2], "w", encoding="utf-8") as handle:
        json.dump(_out, handle)
