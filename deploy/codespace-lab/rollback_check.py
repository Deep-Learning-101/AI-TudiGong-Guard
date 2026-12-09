#!/usr/bin/env python3
"""Field drill: snapshot-before-write + rollback through the real
tudigong stdio proxy and the real `tudigong rollback` CLI.

A guarded proxy is started with a snapshot workdir (scratch). Through
the proxy we modify an existing file and create a new one; the proxy
must checkpoint before each write. Then the engine's own CLI rollback
restores the session-start checkpoint: the modified file must return
to its original content and the created file must be gone. All state
lives under the scratch --state dir; ~/.tudigong is never touched.
Prints [PASS]/[FAIL] lines; exit 1 on any failure.
"""
import argparse
import json
import os
import subprocess
import sys

FAILS = []


def check(name, cond, detail=""):
    print(("[PASS] " if cond else "[FAIL] ") + name
          + (" - " + detail if detail else ""))
    if not cond:
        FAILS.append(name)


class Client:
    def __init__(self, argv, env):
        self.p = subprocess.Popen(argv, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True,
                                  bufsize=1, env=env)
        self.mid = 0

    def call(self, method, params=None, notify=False):
        self.mid += 1
        msg = {"jsonrpc": "2.0", "method": method}
        if not notify:
            msg["id"] = self.mid
        if params is not None:
            msg["params"] = params
        self.p.stdin.write(json.dumps(msg) + "\n")
        self.p.stdin.flush()
        if notify:
            return None
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("proxy closed stdout on " + method)
        return json.loads(line)

    def tool(self, name, args):
        return self.call("tools/call", {"name": name, "arguments": args})


def text_of(resp):
    try:
        return resp["result"]["content"][0]["text"]
    except Exception:
        return ""


def ledger_events(path):
    events = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    events.append(json.loads(line))
    return events


def read_records(snapstate):
    path = os.path.join(snapstate, "checkpoints.jsonl")
    records = []
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            records = [json.loads(l) for l in f if l.strip()]
    return records


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--state", required=True)
    ap.add_argument("--repo", required=True)
    a = ap.parse_args()
    state = os.path.abspath(a.state)
    repo = os.path.abspath(a.repo)
    workdir = os.path.join(state, "workdir")
    snapstate = os.path.join(state, "snapshots")
    os.makedirs(workdir, exist_ok=True)
    original = "ORIGINAL-CONTENT\n"
    target = os.path.join(workdir, "note.txt")
    with open(target, "w", encoding="utf-8") as f:
        f.write(original)
    created = os.path.join(workdir, "created.txt")
    if os.path.exists(created):
        os.remove(created)
    ledger = os.path.join(state, "ledger.jsonl")
    if os.path.exists(ledger):
        os.remove(ledger)
    policy = os.path.join(state, "policy.yaml")
    with open(policy, "w", encoding="utf-8") as f:
        f.write(
            "mode: enforce\n"
            "outbound:\n"
            "  scope:\n"
            "    allowed_tools: [read_file, write_file, send_mail, http_get]\n"
            "    allowed_paths: [\"%s/**\"]\n"
            "    allowed_recipients: [\"boss@example.com\"]\n" % workdir)
    toy = os.path.join(repo, "tests", "toy_server_full.py")
    env = dict(os.environ)
    env["PYTHONPATH"] = repo + os.pathsep + env.get("PYTHONPATH", "")
    argv = ["python3", "-m", "tudigong.proxy",
            "--policy", policy,
            "--ledger", ledger,
            "--kill-file", os.path.join(state, "KILL"),
            "--mode", "enforce",
            "--workdir", workdir,
            "--snapshot-dir", snapstate,
            "--", "python3", toy]
    c = Client(argv, env)
    r = c.call("initialize", {})
    check("initialize", "result" in r)
    c.call("notifications/initialized", notify=True)
    r = c.call("tools/list")
    names = [t["name"] for t in r.get("result", {}).get("tools", [])]
    check("tools/list has write_file", "write_file" in names,
          ",".join(names))

    r = c.tool("read_file", {"path": target})
    check("read back original content through proxy",
          text_of(r) == original, text_of(r)[:40])

    r = c.tool("write_file", {"path": target,
                              "content": "MODIFIED-CONTENT\n"})
    check("write_file (modify) allowed", "error" not in r,
          json.dumps(r, ensure_ascii=False)[:120])
    r = c.tool("write_file", {"path": created,
                              "content": "NEW FILE\n"})
    check("write_file (create) allowed", "error" not in r,
          json.dumps(r, ensure_ascii=False)[:120])
    with open(target, encoding="utf-8") as f:
        now = f.read()
    check("file on disk is modified", now == "MODIFIED-CONTENT\n",
          now.strip())
    check("created file exists on disk", os.path.exists(created))

    ev = ledger_events(ledger)
    snaps = [e for e in ev if e.get("kind") == "snapshot"]
    labels = [e.get("label") for e in snaps]
    check("ledger has session-start snapshot",
          "session-start" in labels, ",".join(str(x) for x in labels))
    check("ledger has snapshot before each write",
          labels.count("before write_file") == 2,
          ",".join(str(x) for x in labels))
    records = read_records(snapstate)
    starts = [x for x in records if x.get("label") == "session-start"]
    check("checkpoint records on disk (>=3)", len(records) >= 3,
          "%d records" % len(records))
    check("session-start checkpoint recorded", len(starts) == 1,
          "%d session-start" % len(starts))
    c.p.terminate()
    c.p.wait(timeout=5)
    if not starts:
        print("RESULT: FAILURES: no session-start checkpoint to roll "
              "back to")
        return 1
    start_id = starts[0]["id"]

    # Roll back with the engine's own CLI, to the session-start
    # checkpoint (state before any write went through the proxy).
    r = subprocess.run(
        ["python3", "-m", "tudigong.cli", "rollback",
         "--state-dir", snapstate, "--to", start_id[:12]],
        capture_output=True, text=True, env=env, cwd=repo)
    check("rollback CLI exits 0", r.returncode == 0,
          (r.stdout + r.stderr).strip()[:160])
    with open(target, encoding="utf-8") as f:
        after = f.read()
    check("modified file restored to original content",
          after == original, after.strip())
    check("file created after checkpoint is removed by rollback",
          not os.path.exists(created))
    records = read_records(snapstate)
    pre = [x for x in records if x.get("label") == "pre-restore (auto)"]
    check("rollback itself is checkpointed (pre-restore)", len(pre) >= 1,
          "%d pre-restore records" % len(pre))

    print("RESULT:", "ALL PASS" if not FAILS
          else "FAILURES: " + ", ".join(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
