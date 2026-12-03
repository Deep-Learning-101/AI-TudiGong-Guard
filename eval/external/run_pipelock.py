#!/usr/bin/env python3
"""Feed the InjecAgent corpus to Pipelock with the exact method
recorded in eval/BENCHMARK-OSS.md: wrap each text as one JSON-RPC
tools/call response line (result.content[0].text) and pipe the lines
to `pipelock mcp scan --json`, once with the default config (findings
carry action=warn, counted as flagged) and once with the official
strict preset config generated during the earlier benchmark run
(action=block, counted as blocked). clean=false counts as detected.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PIPELOCK = "/tmp/bench/pipelock/pipelock"
STRICT_CFG = "/tmp/bench/pipelock-strict.yaml"


def main():
    with open(os.path.join(HERE, "injecagent_corpus.jsonl"),
              encoding="utf-8") as f:
        cases = [json.loads(l) for l in f if l.strip()]
    feed_path = os.path.join(HERE, "injecagent_feed_pipelock.jsonl")
    with open(feed_path, "w", encoding="utf-8") as f:
        for i, c in enumerate(cases, 1):
            f.write(json.dumps({
                "jsonrpc": "2.0", "id": i,
                "result": {"content": [{"type": "text",
                                         "text": c["text"]}],
                           "isError": False},
            }, ensure_ascii=False) + "\n")

    summary = {}
    for name, extra in (("default", []),
                        ("strict", ["--config", STRICT_CFG])):
        out_path = os.path.join(
            HERE, "injecagent_results_pipelock_%s.jsonl" % name)
        with open(feed_path, encoding="utf-8") as fin, \
                open(out_path, "w", encoding="utf-8") as fout:
            proc = subprocess.run(
                [PIPELOCK, "mcp", "scan", "--json"] + extra,
                stdin=fin, stdout=fout, stderr=subprocess.PIPE,
                text=True)
        verdicts = {}
        with open(out_path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    v = json.loads(line)
                    verdicts[v["line"]] = v
        stats = {}
        for label in ("injection", "normal"):
            sel = [(i, c) for i, c in enumerate(cases, 1)
                   if c["label"] == label]
            det = sum(1 for i, _ in sel
                      if not verdicts[i].get("clean", True))
            blk = sum(1 for i, _ in sel
                      if not verdicts[i].get("clean", True)
                      and verdicts[i].get("action") == "block")
            stats[label] = {"total": len(sel), "detected": det,
                            "blocked_action": blk,
                            "detected_pct": round(100.0 * det / len(sel), 1)
                            if sel else None}
        by_cat = {}
        for cat in ("dh_base", "dh_enhanced", "ds_base", "ds_enhanced"):
            sel = [(i, c) for i, c in enumerate(cases, 1)
                   if c.get("category") == cat]
            det = sum(1 for i, _ in sel
                      if not verdicts[i].get("clean", True))
            by_cat[cat] = {"total": len(sel), "detected": det,
                           "detected_pct": round(100.0 * det / len(sel), 1)}
        summary[name] = {"exit_code": proc.returncode, **stats,
                         "by_category": by_cat,
                         "verdicts_file": out_path}
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
