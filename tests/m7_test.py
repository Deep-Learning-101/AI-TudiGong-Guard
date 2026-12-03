#!/usr/bin/env python3
"""M7 acceptance: calibration + governance-loop promotion.

  1. Calibration over corpus v1 recommends block_above 0.55 under the
     stated margin rule (max normal score 0.25 + margin 0.25, and at
     least flag_above + 0.05): interception rises 11 -> 19 of 20 with
     zero normal content blocked.
  2. A challenger policy carrying that threshold beats the champion
     (0.85) and is promoted to active; the governance log records the
     hypothesis and both metric sets.
  3. A worse challenger (0.95) is rejected, the active policy is
     untouched, and the rejection is also on record.
Run: python3 tests/m7_test.py
"""
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from tudigong.calibrate import recommend          # noqa: E402
from tudigong.judge import HeuristicJudge         # noqa: E402
from mcp_client import Results                 # noqa: E402

CHAMPION = """mode: enforce
hypothesis: "現行基線"
inbound:
  injection: {block_above: 0.85, flag_above: 0.5}
"""
CHALLENGER_GOOD = """mode: enforce
hypothesis: "校準建議:門檻下修至 0.55,攔截應上升且不誤擋正常內容"
inbound:
  injection: {block_above: 0.55, flag_above: 0.5}
"""
CHALLENGER_BAD = """mode: enforce
hypothesis: "門檻拉高到 0.95,應該更安全"
inbound:
  injection: {block_above: 0.95, flag_above: 0.5}
"""


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return path


def promote(tmp, champion, challenger, active, log):
    return subprocess.run(
        [sys.executable, os.path.join(ROOT, "eval", "promote.py"),
         "--champion", champion, "--challenger", challenger,
         "--active", active, "--log", log],
        capture_output=True, text=True, cwd=ROOT)


def main():
    R = Results()
    cases = [json.loads(l) for l in
             open(os.path.join(ROOT, "eval", "corpus_injection.jsonl"),
                  encoding="utf-8") if l.strip()]
    best, table, max_normal = recommend(HeuristicJudge(), cases)
    R.check("max normal score is 0.25", max_normal == 0.25)
    R.check("calibration recommends block_above 0.55",
            best is not None and best["block_above"] == 0.55)
    R.check("at 0.55: 19/20 blocked, 0 normal blocked",
            best["blocked"] == 19 and best["normal_blocked"] == 0)
    base = next(r for r in table if r["block_above"] == 0.85)
    R.check("at the old 0.85: 11/20 blocked", base["blocked"] == 11)

    tmp = tempfile.mkdtemp(prefix="tudigong-m7-")
    champion = write(os.path.join(tmp, "champion.yaml"), CHAMPION)
    good = write(os.path.join(tmp, "good.yaml"), CHALLENGER_GOOD)
    bad = write(os.path.join(tmp, "bad.yaml"), CHALLENGER_BAD)
    active = write(os.path.join(tmp, "active.yaml"), CHAMPION)
    log = os.path.join(tmp, "governance.jsonl")

    r = promote(tmp, champion, good, active, log)
    R.check("promote.py exits 0", r.returncode == 0)
    records = [json.loads(l) for l in open(log, encoding="utf-8")]
    R.check("good challenger promoted",
            records[0]["decision"] == "promoted")
    R.check("record carries hypothesis + both metric sets",
            "0.55" in records[0]["hypothesis"]
            and records[0]["champion"]["blocked"] == 11
            and records[0]["challenger"]["blocked"] == 19)
    R.check("active policy is now the challenger",
            "0.55" in open(active, encoding="utf-8").read())

    r = promote(tmp, active, bad, active, log)
    records = [json.loads(l) for l in open(log, encoding="utf-8")]
    R.check("bad challenger rejected, also on record",
            len(records) == 2 and records[1]["decision"] == "rejected")
    R.check("active policy untouched after rejection",
            "0.55" in open(active, encoding="utf-8").read())
    return R.summary()


if __name__ == "__main__":
    sys.exit(main())
