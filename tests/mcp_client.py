#!/usr/bin/env python3
"""Shared test helpers: spawn the tudigong proxy in front of a server and
speak MCP to it as a client."""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Client:
    def __init__(self, proc):
        self.proc = proc
        self.n = 0

    def call(self, method, params=None):
        self.n += 1
        self.proc.stdin.write(json.dumps(
            {"jsonrpc": "2.0", "id": self.n, "method": method,
             "params": params or {}}, ensure_ascii=False) + "\n")
        self.proc.stdin.flush()
        line = self.proc.stdout.readline()
        if not line:
            raise RuntimeError("proxy closed stdout unexpectedly")
        return json.loads(line)

    def tool(self, name, arguments):
        return self.call("tools/call",
                         {"name": name, "arguments": arguments})

    def close(self):
        try:
            self.proc.stdin.close()
        except BrokenPipeError:
            pass
        self.proc.wait(timeout=10)


def start_proxy(ledger, kill, server_script, extra_args=(), env_extra=None,
                policy_text=None, tmp=None, cwd=None):
    argv = [sys.executable, "-m", "tudigong.proxy",
            "--ledger", ledger, "--kill-file", kill]
    if policy_text is not None:
        policy_path = os.path.join(tmp, "policy.yaml")
        with open(policy_path, "w", encoding="utf-8") as f:
            f.write(policy_text)
        argv += ["--policy", policy_path]
    argv += list(extra_args)
    argv += ["--", sys.executable, os.path.join(ROOT, "tests",
                                                server_script)]
    env = dict(os.environ)
    env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
    if env_extra:
        env.update(env_extra)
    proc = subprocess.Popen(argv, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, text=True,
                            encoding="utf-8", bufsize=1, cwd=cwd or ROOT,
                            env=env)
    return Client(proc)


def ledger_events(path):
    return [json.loads(l) for l in open(path, encoding="utf-8")
            if l.strip()]


class Results:
    def __init__(self):
        self.items = []

    def check(self, name, cond):
        self.items.append((name, bool(cond)))
        print(("PASS " if cond else "FAIL ") + name)

    def summary(self):
        failed = [n for n, ok in self.items if not ok]
        print("\n%d/%d passed" % (len(self.items) - len(failed),
                                  len(self.items)))
        return 1 if failed else 0
