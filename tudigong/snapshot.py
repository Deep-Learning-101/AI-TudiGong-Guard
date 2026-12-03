#!/usr/bin/env python3
"""Reversible execution via a shadow git repository.

The guarded workdir keeps its own .git untouched. Tudigong maintains a
separate git dir (in the state dir) whose work tree IS the guarded
dir, and stores full-tree checkpoints with commit-tree, so snapshots
never touch the user's branches, index or HEAD.

Files matched by the workdir's .gitignore are not in git snapshots
(that is git semantics, stated plainly in the README). Policy-listed
extra_paths (e.g. a local .env or sqlite file) are copied alongside
each checkpoint and restored from the copy.

Known limit, shared with every tool in this class: only changes made
through MCP file tools are checkpointed. Commands the agent runs in a
terminal are outside the guarantee.
"""
import json
import os
import shutil
import subprocess
import time

_META = "snapshot_meta.json"
_RECORDS = "checkpoints.jsonl"


class Snapshotter:
    def __init__(self, workdir, state_dir, extra_paths=()):
        self.workdir = os.path.abspath(workdir)
        self.state_dir = os.path.abspath(state_dir)
        self.git_dir = os.path.join(self.state_dir, "shadow.git")
        self.extra_paths = list(extra_paths or [])
        os.makedirs(self.state_dir, exist_ok=True)
        self.env = dict(os.environ)
        self.env.update({
            "GIT_DIR": self.git_dir,
            "GIT_WORK_TREE": self.workdir,
            "GIT_AUTHOR_NAME": "tudigong",
            "GIT_AUTHOR_EMAIL": "tudigong@localhost",
            "GIT_COMMITTER_NAME": "tudigong",
            "GIT_COMMITTER_EMAIL": "tudigong@localhost",
        })
        if not os.path.exists(self.git_dir):
            self._git(["init", "-q"])
            with open(os.path.join(self.state_dir, _META), "w",
                      encoding="utf-8") as f:
                json.dump({"workdir": self.workdir,
                           "extra_paths": self.extra_paths}, f)
        self.records = []
        rec_path = os.path.join(self.state_dir, _RECORDS)
        if os.path.exists(rec_path):
            with open(rec_path, encoding="utf-8") as f:
                self.records = [json.loads(l) for l in f if l.strip()]

    @classmethod
    def from_state_dir(cls, state_dir):
        with open(os.path.join(state_dir, _META), encoding="utf-8") as f:
            meta = json.load(f)
        return cls(meta["workdir"], state_dir, meta.get("extra_paths"))

    def _git(self, args, index=None, check=True):
        env = dict(self.env)
        if index:
            env["GIT_INDEX_FILE"] = index
        r = subprocess.run(["git"] + args, cwd=self.workdir, env=env,
                           capture_output=True, text=True)
        if check and r.returncode != 0:
            raise RuntimeError("git %s failed: %s"
                               % (" ".join(args), r.stderr.strip()))
        return r

    def _index_path(self, tag):
        return os.path.join(self.state_dir, "index-%s" % tag)

    def checkpoint(self, label):
        idx = self._index_path("cp%d" % len(self.records))
        if os.path.exists(idx):
            os.remove(idx)
        self._git(["add", "-A", "--", "."], index=idx)
        tree = self._git(["write-tree"], index=idx).stdout.strip()
        args = ["commit-tree", tree, "-m", label]
        if self.records:
            args += ["-p", self.records[-1]["id"]]
        commit = self._git(args).stdout.strip()
        self._git(["update-ref", "refs/tudigong/head", commit])
        os.remove(idx)
        extras = self._copy_extras(commit)
        record = {"id": commit, "label": label, "tree": tree,
                  "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                  "extras": extras}
        with open(os.path.join(self.state_dir, _RECORDS), "a",
                  encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        self.records.append(record)
        return commit

    def _copy_extras(self, commit):
        stored = []
        for ep in self.extra_paths:
            src = ep if os.path.isabs(ep) else os.path.join(self.workdir, ep)
            if os.path.isfile(src):
                rel = os.path.relpath(src, self.workdir) \
                    if src.startswith(self.workdir) else os.path.basename(src)
                dst = os.path.join(self.state_dir, "extras", commit, rel)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
                stored.append(rel)
        return stored

    def _tree_files(self, commit):
        out = self._git(["ls-tree", "-r", "--name-only", commit]).stdout
        return {l for l in out.splitlines() if l}

    def _ignored(self, relpath):
        r = self._git(["check-ignore", "-q", "--", relpath], check=False)
        return r.returncode == 0

    def restore(self, commit):
        """Restore the workdir to a checkpoint. Takes a pre-restore
        checkpoint first, so the rollback itself can be rolled back.
        Returns the pre-restore checkpoint id."""
        pre = self.checkpoint("pre-restore (auto)")
        target_files = self._tree_files(commit)
        idx = self._index_path("restore")
        if os.path.exists(idx):
            os.remove(idx)
        self._git(["read-tree", commit], index=idx)
        self._git(["checkout-index", "-f", "-a"], index=idx)
        os.remove(idx)
        # Delete files that exist now but are not in the target tree.
        # Ignored files were never snapshotted, so they are left alone.
        for rel in self._tree_files(pre) - target_files:
            full = os.path.join(self.workdir, rel)
            if os.path.isfile(full) and not self._ignored(rel):
                os.remove(full)
                parent = os.path.dirname(full)
                while parent != self.workdir and not os.listdir(parent):
                    os.rmdir(parent)
                    parent = os.path.dirname(parent)
        # Restore extra-path copies.
        src_root = os.path.join(self.state_dir, "extras", commit)
        record = next((r for r in self.records if r["id"] == commit), None)
        for rel in (record or {}).get("extras", []):
            src = os.path.join(src_root, rel)
            dst = os.path.join(self.workdir, rel)
            if os.path.isfile(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
        return pre

    def list_checkpoints(self):
        return list(self.records)
