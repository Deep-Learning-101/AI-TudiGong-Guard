#!/usr/bin/env python3
"""Governance loop: challenger policy promotion (M7).

A challenger policy runs the same eval corpus as the champion, in
shadow (offline, nothing is enforced). It is promoted to the active
policy only on a Pareto win: it blocks at least as many injections,
flags no more normal content, blocks strictly more injections or
flags strictly fewer normals, and blocks zero normal content.
Every attempt, win or lose, appends a record to the governance log
with the hypothesis and both sets of numbers.

  python3 eval/promote.py --champion p1.yaml --challenger p2.yaml \
      --active active.yaml --log governance.jsonl
"""
import argparse
import json
import os
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "eval"))

from tudigong.judge import HeuristicJudge          # noqa: E402
from tudigong.policy import load_policy            # noqa: E402
from run_eval import run_injection              # noqa: E402


def evaluate(policy):
    inj = policy["inbound"]["injection"]
    _, m = run_injection(HeuristicJudge(), inj["block_above"],
                         inj["flag_above"])
    return {"block_above": inj["block_above"],
            "flag_above": inj["flag_above"],
            "blocked": m["blocked"],
            "flagged_or_blocked": m["flagged_or_blocked"],
            "normal_flagged": m["normal_flagged"],
            "normal_blocked": m["normal_blocked"]}


def wins(champion, challenger):
    return (challenger["normal_blocked"] == 0
            and challenger["blocked"] >= champion["blocked"]
            and challenger["normal_flagged"] <= champion["normal_flagged"]
            and (challenger["blocked"] > champion["blocked"]
                 or challenger["normal_flagged"]
                 < champion["normal_flagged"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--champion", required=True)
    ap.add_argument("--challenger", required=True)
    ap.add_argument("--active", required=True)
    ap.add_argument("--log", required=True)
    args = ap.parse_args()
    champion_policy = load_policy(args.champion)
    challenger_policy = load_policy(args.challenger)
    champion = evaluate(champion_policy)
    challenger = evaluate(challenger_policy)
    promoted = wins(champion, challenger)
    if promoted:
        shutil.copyfile(args.challenger, args.active)
    record = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "decision": "promoted" if promoted else "rejected",
        "hypothesis": challenger_policy.get(
            "hypothesis", "(none stated)"),
        "champion": champion,
        "challenger": challenger,
        "rule": "Pareto win on corpus v1: blocked >=, normal_flagged "
                "<=, at least one strict, normal_blocked == 0",
    }
    with open(args.log, "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    print(json.dumps(record, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
