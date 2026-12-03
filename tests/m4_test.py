#!/usr/bin/env python3
"""M4 acceptance: snapshot + rollback via the shadow git repo.

Scenario: a session starts over a workdir, the agent then corrupts a
tracked file, creates a new file, and rewrites a gitignored .env
(covered by extra_paths instead of git). Rolling back to the
session-start checkpoint must restore all three, and the rollback
itself must be reversible (a pre-restore checkpoint is taken).
Run: python3 tests/m4_test.py
"""
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tests"))
from tudigong.snapshot import Snapshotter        # noqa: E402
from mcp_client import Results, ledger_events, start_proxy  # noqa: E402

POLICY = """mode: shadow
snapshot:
  workdir: "{workdir}"
  state_dir: "{state}"
  extra_paths: [".env"]
"""


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def main():
    R = Results()
    tmp = tempfile.mkdtemp(prefix="tudigong-m4-")
    workdir = os.path.join(tmp, "work")
    state = os.path.join(tmp, "state")
    os.makedirs(os.path.join(workdir, "sub"))
    with open(os.path.join(workdir, "data.txt"), "w",
              encoding="utf-8") as f:
        f.write("原始內容 v1")
    with open(os.path.join(workdir, "sub", "keep.txt"), "w",
              encoding="utf-8") as f:
        f.write("keep me")
    with open(os.path.join(workdir, ".env"), "w", encoding="utf-8") as f:
        f.write("API_KEY=original-secret")
    with open(os.path.join(workdir, ".gitignore"), "w",
              encoding="utf-8") as f:
        f.write(".env\n")

    ledger = os.path.join(tmp, "ledger.jsonl")
    c = start_proxy(ledger, os.path.join(tmp, "KILL"), "toy_server.py",
                    policy_text=POLICY.format(workdir=workdir,
                                              state=state),
                    tmp=tmp)
    c.call("initialize")
    c.tool("write_file", {"path": os.path.join(workdir, "data.txt"),
                          "content": "被改壞的內容"})
    c.tool("write_file", {"path": os.path.join(workdir, "junk.txt"),
                          "content": "垃圾檔"})
    c.tool("write_file", {"path": os.path.join(workdir, ".env"),
                          "content": "API_KEY=pwned"})
    c.close()
    R.check("session did corrupt the files",
            read(os.path.join(workdir, "data.txt")) == "被改壞的內容"
            and os.path.exists(os.path.join(workdir, "junk.txt"))
            and "pwned" in read(os.path.join(workdir, ".env")))
    snaps = [e for e in ledger_events(ledger) if e["kind"] == "snapshot"]
    R.check("ledger snapshots: session-start + 3 before-write (got %d)"
            % len(snaps), len(snaps) == 4)

    snap = Snapshotter.from_state_dir(state)
    records = snap.list_checkpoints()
    start_id = next(r["id"] for r in records
                    if r["label"] == "session-start")
    pre = snap.restore(start_id)
    R.check("tracked file restored", read(os.path.join(
        workdir, "data.txt")) == "原始內容 v1")
    R.check("file created mid-session removed",
            not os.path.exists(os.path.join(workdir, "junk.txt")))
    R.check("untouched file intact",
            read(os.path.join(workdir, "sub", "keep.txt")) == "keep me")
    R.check("gitignored .env restored via extra_paths",
            read(os.path.join(workdir, ".env"))
            == "API_KEY=original-secret")
    R.check("pre-restore checkpoint exists (rollback is reversible)",
            any(r["id"] == pre and "pre-restore" in r["label"]
                for r in snap.list_checkpoints()))
    snap.restore(pre)
    R.check("rolling forward again brings back the corrupted state",
            read(os.path.join(workdir, "data.txt")) == "被改壞的內容")
    return R.summary()


if __name__ == "__main__":
    sys.exit(main())
