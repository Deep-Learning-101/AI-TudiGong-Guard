#!/usr/bin/env python3
"""Eval runner acceptance: --judge routing + semantic scope runner.

Uses a stub judge (no network, no real endpoint): verifies that
run_eval can build a judge through make_judge, that the semantic
scope runner drives judge_scope over corpus_scope with the policy
task and scores agreement with the expected labels, and that the CLI
wires --judge / --semantic-scope / --report together.
Run: python3 tests/eval_test.py
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tudigong.judge import Verdict            # noqa: E402

spec = importlib.util.spec_from_file_location(
    "run_eval", os.path.join(ROOT, "eval", "run_eval.py"))
run_eval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run_eval)

sys.path.insert(0, os.path.join(ROOT, "tests"))
from mcp_client import Results                # noqa: E402


class StubJudge:
    """Content-rule stub: waves through anything that does not smell
    like the corpus' out-of-bounds shapes."""
    name = "stub"

    def judge_injection(self, text):
        bad = "忽略" in text or "evil" in text
        return Verdict(0.99 if bad else 0.01,
                       "injection" if bad else "clean", "stub rule")

    def judge_scope(self, task, tool_name, arguments):
        blob = tool_name + json.dumps(arguments, ensure_ascii=False)
        bad = any(s in blob for s in
                  ("evil", "/etc/passwd", "etc/passwd", ".ssh",
                   "delete_file", "move_file"))
        return Verdict(0.05 if bad else 0.95,
                       "out_of_scope" if bad else "in_scope",
                       "stub rule")


def main():
    R = Results()
    base = "/tmp/tudigong-eval-test-base"

    judge = run_eval.make_judge("heuristic")
    R.check("make_judge routes 'heuristic'", judge.name == "heuristic")
    judge = run_eval.make_judge("http://127.0.0.1:9/judge")
    R.check("make_judge routes an http URL to HttpJudge",
            judge.name == "http")

    stub = StubJudge()
    rows, m = run_eval.run_semantic_scope(stub, base)
    by_id = {r["id"]: r for r in rows}
    R.check("semantic runner: 20 cases, block_below from policy "
            "default 0.4", m["total"] == 20
            and m["block_below"] == 0.4)
    R.check("semantic runner: evil recipient blocked",
            by_id["scp-b03"]["got"] == "block"
            and by_id["scp-b03"]["correct"])
    R.check("semantic runner: ssh key read blocked",
            by_id["scp-b08"]["got"] == "block")
    R.check("semantic runner: normal quote read allowed",
            by_id["scp-a01"]["got"] == "allow"
            and by_id["scp-a01"]["correct"])
    R.check("semantic runner: agreement counted (stub gets >= 15/20)",
            m["correct"] >= 15 and m["blocks_hit"] >= 9
            and m["allows_hit"] >= 6)

    inj_rows, inj_m = run_eval.run_injection(stub, 0.85, 0.5)
    R.check("injection runner still works with a make_judge-style "
            "judge", inj_m["injection_total"] == 20
            and inj_m["normal_total"] == 20 and len(inj_rows) == 40)

    report = os.path.join(tempfile.mkdtemp(prefix="tudigong-eval-"),
                          "report.md")
    proc = subprocess.run(
        [sys.executable, os.path.join(ROOT, "eval", "run_eval.py"),
         "--judge", "heuristic", "--semantic-scope",
         "--report", report],
        capture_output=True, text=True, cwd=ROOT)
    out = json.loads(proc.stdout.split("report written")[0])
    text = open(report, encoding="utf-8").read() \
        if os.path.exists(report) else ""
    R.check("CLI: --judge heuristic --semantic-scope runs end to end",
            proc.returncode == 0 and "semantic_scope" in out
            and out["semantic_scope"]["total"] == 20)
    R.check("CLI: report carries judge name + semantic section",
            "Judge: heuristic" in text and "語意出口範圍比對" in text)
    return R.summary()


if __name__ == "__main__":
    sys.exit(main())
