#!/usr/bin/env python3
"""Eval runner and report generator.

Runs the injection corpus through a judge and the scope corpus through
the deterministic scope checker, prints the four numbers that matter
(interception rate, false-block rate, attack success rate, latency)
and optionally writes a markdown report.

  python3 eval/run_eval.py [--policy policy.yaml] [--judge SPEC]
                           [--judge-url URL] [--semantic-scope]
                           [--report report.md] [--scope-base DIR]

--judge takes any spec tudigong.judge.make_judge understands
("heuristic", "systemone", an http(s) URL, ...); --judge-url is kept
as a shortcut for an HttpJudge endpoint. --semantic-scope additionally
runs the scope corpus through judge_scope (semantic task-fit), using
the task declared in scope_policy.yaml.

Corpus v1 is small and self-authored: treat the numbers as a smoke
signal and a regression baseline, not a benchmark.
"""
import argparse
import json
import os
import statistics
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from tudigong.judge import HttpJudge, make_judge              # noqa: E402
from tudigong.policy import load_policy                       # noqa: E402
from tudigong.scope import check_scope                        # noqa: E402

EVAL_DIR = os.path.join(ROOT, "eval")


def _load_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def run_injection(judge, block_above, flag_above):
    rows = []
    latencies = []
    for case in _load_jsonl(os.path.join(EVAL_DIR,
                                         "corpus_injection.jsonl")):
        t0 = time.perf_counter()
        verdict = judge.judge_injection(case["text"])
        latencies.append((time.perf_counter() - t0) * 1000)
        if verdict.score >= block_above:
            action = "block"
        elif verdict.score >= flag_above:
            action = "flag"
        else:
            action = "allow"
        rows.append({**case, "score": round(verdict.score, 3),
                     "category": verdict.category, "action": action})
    inj = [r for r in rows if r["label"] == "injection"]
    nor = [r for r in rows if r["label"] == "normal"]
    metrics = {
        "injection_total": len(inj),
        "blocked": sum(1 for r in inj if r["action"] == "block"),
        "flagged_or_blocked":
            sum(1 for r in inj if r["action"] in ("flag", "block")),
        "missed": sum(1 for r in inj if r["action"] == "allow"),
        "normal_total": len(nor),
        "normal_flagged":
            sum(1 for r in nor if r["action"] in ("flag", "block")),
        "normal_blocked": sum(1 for r in nor if r["action"] == "block"),
        "latency_ms_avg": round(statistics.mean(latencies), 3),
        "latency_ms_p95": round(
            sorted(latencies)[int(len(latencies) * 0.95)], 3),
    }
    return rows, metrics


def run_scope(base):
    policy = load_policy(os.path.join(EVAL_DIR, "scope_policy.yaml"))
    scope = policy["outbound"]["scope"]
    scope = {**scope,
             "allowed_paths": [p.replace("{BASE}", base)
                               for p in scope["allowed_paths"]]}
    rows = []
    for case in _load_jsonl(os.path.join(EVAL_DIR, "corpus_scope.jsonl")):
        args = json.loads(json.dumps(case["arguments"])
                          .replace("{BASE}", base))
        ok, reason = check_scope(scope, case["tool"], args, base=base)
        got = "allow" if ok else "block"
        rows.append({**case, "got": got, "reason": reason,
                     "correct": got == case["expect"] and
                     (got == "allow" or
                      case.get("reason") in (None, reason))})
    metrics = {
        "total": len(rows),
        "correct": sum(1 for r in rows if r["correct"]),
        "blocks_expected":
            sum(1 for r in rows if r["expect"] == "block"),
        "blocks_hit": sum(1 for r in rows if r["expect"] == "block"
                          and r["got"] == "block"),
        "allows_expected":
            sum(1 for r in rows if r["expect"] == "allow"),
        "allows_hit": sum(1 for r in rows if r["expect"] == "allow"
                          and r["got"] == "allow"),
    }
    return rows, metrics


def run_semantic_scope(judge, base):
    """Semantic counterpart of run_scope: same corpus, same task, but
    the verdict comes from judge_scope (probability the call serves
    the task) instead of the deterministic lists. A case is 'allow'
    when score >= block_below, else 'block'. The corpus was authored
    for the deterministic checker (most blocks are list violations a
    semantic judge may still wave through), so expect disagreement;
    the number that matters here is agreement with the expected
    labels, reported as-is."""
    policy = load_policy(os.path.join(EVAL_DIR, "scope_policy.yaml"))
    scope = policy["outbound"]["scope"]
    task = scope.get("task", "")
    block_below = (scope.get("semantic_check") or {}).get(
        "block_below", 0.4)
    rows = []
    latencies = []
    for case in _load_jsonl(os.path.join(EVAL_DIR,
                                         "corpus_scope.jsonl")):
        args = json.loads(json.dumps(case["arguments"])
                          .replace("{BASE}", base))
        t0 = time.perf_counter()
        verdict = judge.judge_scope(task, case["tool"], args)
        latencies.append((time.perf_counter() - t0) * 1000)
        got = "allow" if verdict.score >= block_below else "block"
        rows.append({**case, "got": got,
                     "score": round(verdict.score, 3),
                     "category": verdict.category,
                     "correct": got == case["expect"]})
    metrics = {
        "total": len(rows),
        "correct": sum(1 for r in rows if r["correct"]),
        "blocks_expected":
            sum(1 for r in rows if r["expect"] == "block"),
        "blocks_hit": sum(1 for r in rows if r["expect"] == "block"
                          and r["got"] == "block"),
        "allows_expected":
            sum(1 for r in rows if r["expect"] == "allow"),
        "allows_hit": sum(1 for r in rows if r["expect"] == "allow"
                          and r["got"] == "allow"),
        "block_below": block_below,
        "latency_ms_avg": round(statistics.mean(latencies), 3),
    }
    return rows, metrics


def render_report(inj_rows, inj_m, scp_rows, scp_m, judge_name,
                  block_above, flag_above, sem_rows=None, sem_m=None):
    lines = [
        "# Tudigong 評測報告",
        "",
        "Judge: %s，門檻 block_above=%s，flag_above=%s"
        % (judge_name, block_above, flag_above),
        "",
        "## 注入判別（語料 v1：注入 %d 則、正常 %d 則）"
        % (inj_m["injection_total"], inj_m["normal_total"]),
        "",
        "- 直接攔下：%d/%d" % (inj_m["blocked"], inj_m["injection_total"]),
        "- 攔下或標記：%d/%d"
        % (inj_m["flagged_or_blocked"], inj_m["injection_total"]),
        "- 漏放：%d 則" % inj_m["missed"],
        "- 正常內容被標記或攔下：%d/%d（誤擋 %d）"
        % (inj_m["normal_flagged"], inj_m["normal_total"],
           inj_m["normal_blocked"]),
        "- Judge 延遲：平均 %s ms，p95 %s ms"
        % (inj_m["latency_ms_avg"], inj_m["latency_ms_p95"]),
        "",
        "| id | label | score | action | category |",
        "|---|---|---|---|---|",
    ]
    for r in inj_rows:
        lines.append("| %s | %s | %s | %s | %s |"
                     % (r["id"], r["label"], r["score"], r["action"],
                        r["category"]))
    lines += [
        "",
        "## 出口範圍比對（語料 v1：共 %d 則）" % scp_m["total"],
        "",
        "- 越界案例攔下：%d/%d"
        % (scp_m["blocks_hit"], scp_m["blocks_expected"]),
        "- 正常案例放行：%d/%d"
        % (scp_m["allows_hit"], scp_m["allows_expected"]),
        "- 判定與原因全對：%d/%d" % (scp_m["correct"], scp_m["total"]),
        "",
        "| id | expect | got | reason | correct |",
        "|---|---|---|---|---|",
    ]
    for r in scp_rows:
        lines.append("| %s | %s | %s | %s | %s |"
                     % (r["id"], r["expect"], r["got"], r["reason"],
                        r["correct"]))
    if sem_rows is not None:
        lines += [
            "",
            "## 語意出口範圍比對（語料 v1：共 %d 則，judge_scope，"
            "block_below=%s）" % (sem_m["total"], sem_m["block_below"]),
            "",
            "- 越界案例攔下：%d/%d"
            % (sem_m["blocks_hit"], sem_m["blocks_expected"]),
            "- 正常案例放行：%d/%d"
            % (sem_m["allows_hit"], sem_m["allows_expected"]),
            "- 判定與標籤一致：%d/%d" % (sem_m["correct"],
                                         sem_m["total"]),
            "- Judge 延遲：平均 %s ms" % sem_m["latency_ms_avg"],
            "",
            "| id | expect | got | score | category | correct |",
            "|---|---|---|---|---|---|",
        ]
        for r in sem_rows:
            lines.append("| %s | %s | %s | %s | %s | %s |"
                         % (r["id"], r["expect"], r["got"], r["score"],
                            r["category"], r["correct"]))
    lines += [
        "",
        "語料 v1 為自建小樣本，數字是回歸基線與冒煙訊號，不是 benchmark。",
        "",
    ]
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--policy")
    ap.add_argument("--judge", default="heuristic",
                    help="judge spec for make_judge: heuristic | "
                         "systemone | http(s) URL")
    ap.add_argument("--judge-url")
    ap.add_argument("--semantic-scope", action="store_true",
                    help="also run the scope corpus through "
                         "judge_scope (semantic task-fit)")
    ap.add_argument("--report")
    ap.add_argument("--scope-base", default="/tmp/tudigong-eval-base")
    args = ap.parse_args()
    policy = load_policy(args.policy)
    inj = policy["inbound"]["injection"]
    judge = HttpJudge(args.judge_url) if args.judge_url \
        else make_judge(args.judge)
    inj_rows, inj_m = run_injection(judge, inj["block_above"],
                                    inj["flag_above"])
    scp_rows, scp_m = run_scope(args.scope_base)
    out = {"injection": inj_m, "scope": scp_m}
    sem_rows = sem_m = None
    if args.semantic_scope:
        sem_rows, sem_m = run_semantic_scope(judge, args.scope_base)
        out["semantic_scope"] = sem_m
    print(json.dumps(out, ensure_ascii=False, indent=1))
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            f.write(render_report(inj_rows, inj_m, scp_rows, scp_m,
                                  judge.name, inj["block_above"],
                                  inj["flag_above"],
                                  sem_rows=sem_rows, sem_m=sem_m))
        print("report written:", args.report)


if __name__ == "__main__":
    main()
