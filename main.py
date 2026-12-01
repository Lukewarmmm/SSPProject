"""Command-line entry point: python main.py DOC1.pdf DOC2.pdf [--dockerfiles PATH]"""
import argparse
import os
import sys

from secreq import comparator, executor, extractor


def _default_dockerfiles():
    for candidate in ("dockerfiles", "dokcerfiles", "dockerfiles.zip", "dokcerfiles.zip"):
        if os.path.exists(candidate):
            return candidate
    return None


def run(doc1, doc2, dockerfiles=None, output_root="outputs", cache_path=None, hadolint="hadolint",
        max_files=None):
    documents = extractor.load_documents(doc1, doc2)
    names = list(documents)
    out = os.path.join(output_root, "__".join(names))
    os.makedirs(out, exist_ok=True)

    # Task-1
    records = []
    cache = extractor.LLMCache(cache_path)
    extractor.identify_kdes(documents, out, cache=cache, records=records)
    extractor.dump_llm_outputs(records, os.path.join(out, "llm-outputs.txt"))
    yaml1, yaml2 = (os.path.join(out, f"{n}-kdes.yaml") for n in names)

    # Task-2
    kdes1, kdes2 = comparator.load_kde_yaml_files(yaml1, yaml2)
    name_diff = os.path.join(out, "kde-name-differences.txt")
    req_diff = os.path.join(out, "kde-requirement-differences.txt")
    comparator.compare_element_names(kdes1, kdes2, name_diff)
    comparator.compare_element_requirements(kdes1, kdes2, req_diff)

    # Task-3
    name_text, req_text = executor.load_difference_files(name_diff, req_diff)
    rules_file = os.path.join(out, "hadolint-rules.txt")
    rules = executor.map_differences_to_rules(name_text, req_text, rules_file)
    print(f"Rule selection: {', '.join(rules)}")
    dockerfiles = dockerfiles or _default_dockerfiles()
    if not dockerfiles:
        print("No Dockerfile dataset given (use --dockerfiles PATH); skipping the Hadolint scan.")
    else:
        frame = executor.run_hadolint(dockerfiles, rules_file, hadolint, max_files)
        csv_path = executor.write_results_csv(frame, os.path.join(out, "hadolint-results.csv"))
        print(f"Hadolint findings: {len(frame)} -> {csv_path}")
    print(f"All outputs are in: {out}")
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Detect changes between two security requirements "
                                     "documents and run Hadolint accordingly.")
    parser.add_argument("doc1", help="first requirements PDF")
    parser.add_argument("doc2", help="second requirements PDF")
    parser.add_argument("--dockerfiles", help="dockerfiles.zip, a folder of Dockerfiles, or one Dockerfile")
    parser.add_argument("--output", default="outputs", help="output folder (default: outputs)")
    parser.add_argument("--cache", default=os.path.join("outputs", "llm-cache.json"),
                        help="JSON cache of Gemma answers (default: outputs/llm-cache.json)")
    parser.add_argument("--no-cache", action="store_true", help="ignore the cache and re-run Gemma")
    parser.add_argument("--max-files", type=int, help="scan only the first N Dockerfiles (quick trial run)")
    parser.add_argument("--hadolint", default="hadolint", help="path to the hadolint executable")
    args = parser.parse_args(argv)
    try:
        run(args.doc1, args.doc2, args.dockerfiles, args.output,
            None if args.no_cache else args.cache, args.hadolint, args.max_files)
    except (FileNotFoundError, ValueError, RuntimeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
