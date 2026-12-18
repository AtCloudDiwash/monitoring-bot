"""Keep one small state file on an independent Git branch across Actions runs."""
import json
import os
from pathlib import Path
import subprocess


REF = "refs/heads/monitor-state"
LOCAL = Path(".monitor-incidents.json")


def git(*args, data=None):
    return subprocess.run(
        ["git", *args], input=data, text=True, stdout=subprocess.PIPE,
        check=True, timeout=45,
    ).stdout.strip()


class IncidentStore:
    def __init__(self, simulation=False):
        self.simulation = simulation
        self.remote = os.getenv("GITHUB_ACTIONS") == "true"
        self.parent = None
        self.needs_initialization = False

    def read(self):
        if self.simulation:
            return {}
        if not self.remote:
            return json.loads(LOCAL.read_text()) if LOCAL.exists() else {}
        # Only a successful lookup with no match means this is the first run.
        if not git("ls-remote", "--heads", "origin", REF):
            self.needs_initialization = True
            return {}
        git("fetch", "--no-tags", "--depth=1", "origin", REF)
        self.parent = git("rev-parse", "FETCH_HEAD")
        return json.loads(git("show", f"{self.parent}:incidents.json"))

    def save(self, active):
        if self.simulation:
            return
        content = json.dumps(active, indent=2, sort_keys=True) + "\n"
        if not self.remote:
            tmp = LOCAL.with_suffix(".tmp")
            tmp.write_text(content)
            tmp.replace(LOCAL)
            return

        # Construct a one-file commit without checking out or staging on main.
        blob = git("hash-object", "-w", "--stdin", data=content)
        tree = git("mktree", data=f"100644 blob {blob}\tincidents.json\n")
        parents = ["-p", self.parent] if self.parent else []
        commit = git(
            "-c", "user.name=github-actions[bot]",
            "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
            "commit-tree", tree, *parents, "-m", "Update active website incidents",
        )
        # A normal push rejects concurrent updates instead of overwriting them.
        git("push", "origin", f"{commit}:{REF}")
        self.parent = commit
