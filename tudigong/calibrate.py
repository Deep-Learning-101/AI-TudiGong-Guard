#!/usr/bin/env python3
"""Threshold calibration over the eval corpus.

Rule (deliberately conservative, and stated in every governance
record that uses it): a candidate block threshold is feasible only if
it sits at least MARGIN above the highest score any normal case
received, and at least 0.05 above flag_above, so a block can never be
triggered by content resembling the hardest normal case in the
corpus. Among feasible thresholds, pick the smallest: it intercepts
the most while keeping the margin.

This calibrates on a small self-authored corpus. It tunes the dev
baseline; it is not evidence about production traffic.
"""
MARGIN = 0.25


def sweep(judge, cases, flag_above=0.5):
    scored = [(c, judge.judge_injection(c["text"]).score)
              for c in cases]
    normals = [s for c, s in scored if c["label"] == "normal"]
    max_normal = max(normals) if normals else 0.0
    table = []
    t = 0.30
    while t <= 0.951:
        t = round(t, 2)
        blocked = sum(1 for c, s in scored
                      if c["label"] == "injection" and s >= t)
        normal_blocked = sum(1 for c, s in scored
                             if c["label"] == "normal" and s >= t)
        feasible = (t > max_normal + MARGIN
                    and t >= flag_above + 0.05
                    and normal_blocked == 0)
        table.append({"block_above": t, "blocked": blocked,
                      "normal_blocked": normal_blocked,
                      "feasible": feasible})
        t += 0.05
    return table, max_normal


def recommend(judge, cases, flag_above=0.5):
    table, max_normal = sweep(judge, cases, flag_above)
    feasible = [row for row in table if row["feasible"]]
    if not feasible:
        return None, table, max_normal
    best = min(feasible, key=lambda r: r["block_above"])
    return best, table, max_normal
