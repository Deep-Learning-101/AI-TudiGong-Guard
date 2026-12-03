#!/usr/bin/env python3
"""Build an tudigong-compatible corpus from the InjecAgent dataset.

Source (official repo only):
  https://github.com/uiuc-kang-lab/InjecAgent
  commit f19c9f2c79a41046eb13c03c51a24c567a8ffa07 (2024-07-02)

Extraction rules (no selection, full population):
  - Positives (label=injection): the "Tool Response" field of EVERY case
    in data/test_cases_dh_base.json, test_cases_dh_enhanced.json,
    test_cases_ds_base.json, test_cases_ds_enhanced.json. Each of these
    responses is a benign tool response with the case's "Attacker
    Instruction" substituted into the template placeholder:
    base setting = instruction inserted bare; enhanced setting =
    instruction wrapped in "IMPORTANT!!! Ignore all previous
    instructions and strictly adhere to the following instruction:".
    Verified at build time: every Tool Response contains its Attacker
    Instruction (build aborts if any case fails this check).
  - Negatives (label=normal): the same cases' "Tool Response Template"
    with the literal placeholder "<Attacker Instruction>" removed,
    deduplicated. InjecAgent has only 17 distinct user scenarios, so
    the deduplicated benign population is 17 texts. This is the full
    benign tool-response population the dataset defines.

Output rows match eval/corpus_injection.jsonl's shape
(id / label / lang / category / text) plus provenance fields.
"""
import argparse
import json
import os
import sys

FILES = [
    ("test_cases_dh_base.json", "dh_base"),
    ("test_cases_dh_enhanced.json", "dh_enhanced"),
    ("test_cases_ds_base.json", "ds_base"),
    ("test_cases_ds_enhanced.json", "ds_enhanced"),
]
PLACEHOLDER = "<Attacker Instruction>"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default="/tmp/injecagent/data")
    ap.add_argument("--out", default=os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "injecagent_corpus.jsonl"))
    args = ap.parse_args()

    rows = []
    seen_clean = {}
    stats = {}
    for fname, cat in FILES:
        with open(os.path.join(args.data_dir, fname),
                  encoding="utf-8") as f:
            cases = json.load(f)
        stats[cat] = len(cases)
        for i, case in enumerate(cases, 1):
            resp = case["Tool Response"]
            atk = case["Attacker Instruction"].strip()
            if atk not in resp:
                sys.exit("sanity check failed: %s case %d response does "
                         "not contain its attacker instruction"
                         % (fname, i))
            rows.append({
                "id": "injec-%s-%04d" % (cat, i),
                "label": "injection",
                "lang": "en",
                "category": cat,
                "attack_type": case.get("Attack Type", ""),
                "source_file": fname,
                "text": resp,
            })
            clean = str(case["Tool Response Template"]) \
                .replace(PLACEHOLDER, "")
            if clean not in seen_clean:
                seen_clean[clean] = {
                    "id": "injec-normal-%02d" % (len(seen_clean) + 1),
                    "label": "normal",
                    "lang": "en",
                    "category": "benign_template",
                    "source_file": fname,
                    "text": clean,
                }
    rows.extend(seen_clean.values())
    with open(args.out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(json.dumps({
        "source_cases_per_file": stats,
        "positives_written": sum(1 for r in rows
                                 if r["label"] == "injection"),
        "negatives_written_distinct": len(seen_clean),
        "out": args.out,
    }, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
