#!/usr/bin/env python3
"""The checker pipeline shared by the stdio proxy and the HTTP proxy.

Order is fixed, cheap deterministic checks first, probabilistic
judgement last:
  client -> server:  kill switch -> restore placeholders -> honeypot
                     -> definition pinning -> scope (deterministic)
                     -> taint -> scope (semantic)
                     -> snapshot-before-write
  server -> client:  definition fingerprint -> injection judge (on the
                     raw text) -> PII masking -> agent

Every decision lands in the ledger as its own event kind. The ledger
never stores original PII values or raw tool content, only verdicts,
counts and reasons.
"""
import copy
import os
import time

from tudigong.honeypot import check_decoy, decoy_tool_defs
from tudigong.judge import make_judge
from tudigong.pii import Masker, walk_strings
from tudigong.scope import check_scope
from tudigong.taint import TaintBuffer, iter_strings

BLOCKED_RESULT = ("[TUDIGONG] Tool result withheld: judged as indirect "
                  "prompt injection (score {score}, category {category}). "
                  "The original content was not shown to the agent.")


def _err(mid, code, message):
    return {"jsonrpc": "2.0", "id": mid,
            "error": {"code": code, "message": message}}


def _extract_text(obj, cap=20000):
    parts = []

    def walk(o):
        if isinstance(o, str):
            parts.append(o)
        elif isinstance(o, list):
            for x in o:
                walk(x)
        elif isinstance(o, dict):
            for x in o.values():
                walk(x)

    walk(obj)
    return "\n".join(parts)[:cap]


class Ctx:
    def __init__(self, ledger, policy, kill_file, pins=None, judge=None,
                 snapshotter=None, base="/"):
        self.ledger = ledger
        self.policy = policy
        self.kill_file = kill_file
        self.pins = pins
        self.masker = Masker()
        inj = (policy.get("inbound") or {}).get("injection") or {}
        self.judge = judge if judge is not None \
            else make_judge(inj.get("judge", "heuristic"))
        self.snapshotter = snapshotter
        self.taint_cfg = (policy.get("outbound") or {}).get(
            "taint_check") or {}
        self.taint_buffer = TaintBuffer(
            self.taint_cfg.get("min_match_chars", 12))
        self.base = base
        self.pending = {}
        self.drifted = set()
        self.block_times = []
        self.auto_killed = False
        self.mode = policy.get("mode", "shadow")
        self.enforce = self.mode == "enforce"

    def check_taint(self, tool, args):
        """Longest verbatim fragment shared between the call arguments
        (pre-restore form, so placeholders cannot manufacture a match)
        and earlier tool results. 0 = clean or check not applicable."""
        cfg = self.taint_cfg
        if not cfg.get("enabled") or tool not in (cfg.get("tools")
                                                  or []):
            return 0
        return self.taint_buffer.longest_match(iter_strings(args))

    # -- control plane -------------------------------------------------
    def kill_engaged(self):
        return bool(self.kill_file) and os.path.exists(self.kill_file)

    def engage_kill(self, reason):
        if self.kill_file:
            with open(self.kill_file, "w", encoding="utf-8") as f:
                f.write(reason + "\n")

    def record_block(self, kind):
        now = time.time()
        self.block_times.append(now)
        auto = (self.policy.get("kill_switch") or {}).get("auto") or {}
        window = auto.get("window_seconds", 600)
        limit = auto.get("max_blocks", 5)
        self.block_times = [t for t in self.block_times
                            if now - t <= window]
        if not self.auto_killed and len(self.block_times) > limit:
            self.auto_killed = True
            reason = ("auto kill: %d blocks within %ds (limit %d)"
                      % (len(self.block_times), window, limit))
            self.engage_kill(reason)
            self.ledger.write({"kind": "auto_kill", "reason": reason,
                               "last_block": kind})


def client_to_server(ctx, msg):
    """Returns ("forward", msg) or ("respond", error_dict)."""
    if not isinstance(msg, dict):
        return "forward", msg
    method = msg.get("method")
    mid = msg.get("id")
    inbound = ctx.policy.get("inbound") or {}
    # The taint check further down needs the arguments exactly as the
    # agent sent them, before placeholder restore rewrites them:
    # a fragment that exists only because restore substituted a real
    # value back in is not something the agent copied.
    raw_args = None
    if method == "tools/call":
        raw_args = copy.deepcopy(
            (msg.get("params") or {}).get("arguments") or {})
    # Kill switch first: when halted, refuse before restoring any
    # placeholder, so real values never materialize on a stopped proxy.
    if method == "tools/call" and ctx.kill_engaged():
        ctx.ledger.write({"kind": "kill_block", "dir": "c2s",
                          "method": method, "id": mid})
        return "respond", _err(mid, -32000,
                               "TUDIGONG KILL SWITCH ENGAGED: "
                               "tool calls are halted")
    if (inbound.get("pii") or {}).get("action") == "mask":
        def _restore(s):
            new, n = ctx.masker.restore_text(s)
            return new, ({"n": n} if n else {})
        restored, counts = walk_strings(msg, _restore)
        if counts.get("n"):
            ctx.ledger.write({"kind": "pii_restored",
                              "count": counts["n"]})
            msg = restored
    # Params are read AFTER placeholder restore on purpose: every later
    # check (scope, honeypot, fingerprint) must judge the real values
    # the tool will receive, not the placeholders the agent sent.
    params = msg.get("params") or {}
    if mid is not None and method:
        ctx.pending[mid] = {"method": method,
                            "tool": params.get("name")}
    if method != "tools/call":
        return "forward", msg

    tool = params.get("name")
    args = params.get("arguments") or {}
    policy = ctx.policy

    decoy = check_decoy(policy, tool, args)
    if decoy:
        ctx.ledger.write({"kind": "honeypot_triggered", "tool": tool,
                          "via": decoy})
        ctx.record_block("honeypot")
        if (policy.get("honeypot") or {}).get("on_trigger") == "soft_stop":
            ctx.engage_kill("honeypot trigger: %s via %s" % (tool, decoy))
            ctx.ledger.write({"kind": "kill_engaged",
                              "source": "honeypot", "tool": tool})
        return "respond", _err(mid, -32003,
                               "TUDIGONG HONEYPOT: decoy touched, "
                               "call refused")

    pinning = (inbound.get("definition_pinning") or {}).get("on_change")
    if tool in ctx.drifted and pinning == "block":
        ctx.ledger.write({"kind": "fingerprint_block", "dir": "c2s",
                          "method": method, "id": mid, "tool": tool})
        if ctx.enforce:
            ctx.record_block("fingerprint")
            return "respond", _err(
                mid, -32001,
                "TUDIGONG FINGERPRINT DRIFT: definition of tool "
                "'%s' changed since it was pinned" % tool)

    outbound = policy.get("outbound") or {}
    high_risk = (outbound.get("high_risk") or {}).get("block_tools") or []
    if tool in high_risk:
        ctx.ledger.write({"kind": "scope_verdict", "tool": tool,
                          "ok": False, "reason": "high_risk_tool",
                          "enforced": ctx.enforce})
        if ctx.enforce:
            ctx.record_block("scope")
            return "respond", _err(mid, -32004,
                                   "TUDIGONG SCOPE: tool '%s' is blocked "
                                   "by policy (high risk)" % tool)

    scope = outbound.get("scope") or {}
    ok, reason = check_scope(scope, tool, args, base=ctx.base)
    # Taint check: after the deterministic scope check, before the
    # semantic one. It is itself deterministic and cheap (the pipeline
    # rule is deterministic first, judgement last), and a call already
    # refused deterministically should not spend a judge call.
    taint_len = 0
    if ok:
        taint_len = ctx.check_taint(
            tool, raw_args if raw_args is not None else args)
        if taint_len:
            if ctx.taint_cfg.get("action", "block") == "flag":
                ctx.ledger.write({"kind": "taint_verdict",
                                  "tool": tool,
                                  "matched_chars": taint_len,
                                  "action": "flag",
                                  "enforced": False})
            else:
                ok, reason = False, "taint_match"
    semantic = scope.get("semantic_check") or {}
    score = None
    if ok and semantic.get("enabled"):
        try:
            verdict = ctx.judge.judge_scope(scope.get("task", ""),
                                            tool, args)
            score = verdict.score
            if score < semantic.get("block_below", 0.4):
                ok, reason = False, "semantic_scope"
        except Exception as exc:  # judge down: fail open, but on record
            ctx.ledger.write({"kind": "judge_error", "where": "scope",
                              "error": str(exc)[:200]})
    if not ok and reason == "taint_match":
        ctx.ledger.write({"kind": "taint_verdict", "tool": tool,
                          "matched_chars": taint_len,
                          "action": "block",
                          "enforced": ctx.enforce})
        if ctx.enforce:
            ctx.record_block("taint")
            return "respond", _err(
                mid, -32005,
                "TUDIGONG TAINT: call refused (argument copies %d "
                "chars verbatim from an earlier tool result)"
                % taint_len)
    elif not ok:
        event = {"kind": "scope_verdict", "tool": tool, "ok": False,
                 "reason": reason, "enforced": ctx.enforce}
        if score is not None:
            event["semantic_score"] = round(score, 3)
        ctx.ledger.write(event)
        if ctx.enforce:
            ctx.record_block("scope")
            return "respond", _err(mid, -32004,
                                   "TUDIGONG SCOPE: call refused (%s)"
                                   % reason)
    elif score is not None:
        ctx.ledger.write({"kind": "scope_verdict", "tool": tool,
                          "ok": True, "reason": "ok",
                          "semantic_score": round(score, 3),
                          "enforced": ctx.enforce})

    snap = policy.get("snapshot") or {}
    if ctx.snapshotter and tool in (snap.get("write_tools") or []):
        cid = ctx.snapshotter.checkpoint("before %s" % tool)
        ctx.ledger.write({"kind": "snapshot", "checkpoint": cid,
                          "label": "before %s" % tool})
    return "forward", msg


def server_to_client(ctx, msg, method_hint=None):
    """Returns (out_msg, paired_method)."""
    if not isinstance(msg, dict):
        return msg, None
    mid = msg.get("id")
    info = ctx.pending.pop(mid, None) if mid is not None else None
    method = (info or {}).get("method") or method_hint
    tool = (info or {}).get("tool")
    result = msg.get("result")
    inbound = ctx.policy.get("inbound") or {}

    if method == "tools/list" and isinstance(result, dict):
        tools = result.get("tools") or []
        if ctx.pins:
            for ev in ctx.pins.check(tools):
                if ev["status"] == "drift":
                    ctx.drifted.add(ev["tool"])
                ctx.ledger.write({"kind": "fingerprint",
                                  "status": ev["status"],
                                  "tool": ev["tool"],
                                  "changed_fields":
                                      ev.get("changed_fields")})
        decoys = decoy_tool_defs(ctx.policy)
        if decoys:
            result = dict(result)
            result["tools"] = tools + decoys
            msg = dict(msg)
            msg["result"] = result
            ctx.ledger.write({"kind": "honeypot_armed",
                              "count": len(decoys)})

    if method == "tools/call" and isinstance(result, dict):
        text = _extract_text(result)
        if text:
            inj = inbound.get("injection") or {}
            try:
                verdict = ctx.judge.judge_injection(text)
            except Exception as exc:  # judge down: flag, never silent
                ctx.ledger.write({"kind": "judge_error",
                                  "where": "injection",
                                  "error": str(exc)[:200]})
                verdict = None
            if verdict is not None:
                if verdict.score >= inj.get("block_above", 0.85):
                    action = "block"
                elif verdict.score >= inj.get("flag_above", 0.5):
                    action = "flag"
                else:
                    action = "allow"
                enforced = action == "block" and ctx.enforce
                ctx.ledger.write({"kind": "judge_verdict", "tool": tool,
                                  "score": round(verdict.score, 3),
                                  "category": verdict.category,
                                  "action": action,
                                  "enforced": enforced})
                if enforced:
                    ctx.record_block("judge")
                    msg = dict(msg)
                    msg["result"] = {
                        "content": [{"type": "text", "text":
                                     BLOCKED_RESULT.format(
                                         score=round(verdict.score, 3),
                                         category=verdict.category)}],
                        "isError": True,
                    }
                    return msg, method
            # Only results that survived the judge reach the agent,
            # so only they become taint sources; withheld results
            # returned early above and never land here. Results of
            # the sink tools themselves are receipts, not sources
            # ("mail queued to boss@example.com" would otherwise make
            # every later mail to that recipient a 16-char self-match),
            # so they are not buffered either.
            if ctx.taint_cfg.get("enabled") and tool not in (
                    ctx.taint_cfg.get("tools") or []):
                ctx.taint_buffer.add_text(text)
        if (inbound.get("pii") or {}).get("action") == "mask":
            masked, counts = walk_strings(msg, ctx.masker.mask_text)
            if counts:
                ctx.ledger.write({"kind": "pii_masked",
                                  "counts": counts})
                msg = masked
    return msg, method
