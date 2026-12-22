#!/usr/bin/env python3
"""Shared task register using a dedicated Git branch and non-force pushes."""
import argparse
import datetime
import json
import subprocess
import tempfile
import uuid
from pathlib import Path

REF = "refs/heads/project-keeper-state"
FILE = "tasks.json"
ACTIVE = ("claimed", "in_progress", "review", "changes_requested", "blocked")
ALLOWED = {
    "start": ("claimed", "changes_requested"),
    "heartbeat": ("claimed", "in_progress", "changes_requested"),
    "submit": ("in_progress",),
    "request-changes": ("review",),
    "finish": ("review",),
    "block": ("claimed", "in_progress", "review", "changes_requested"),
    "handoff": ACTIVE,
    "release": ACTIVE,
}


def git(cwd, *args):
    p = subprocess.run(["git", "-C", str(cwd), *args], text=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        raise ValueError(p.stderr.strip() or "Git operation failed")
    return p.stdout.strip()


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def transition(data, a):
    tasks = data["tasks"]
    if a.command == "add":
        if a.task in tasks:
            raise ValueError("Task already exists")
        if not a.scope or not a.title:
            raise ValueError("Title and conflict scope required")
        tasks[a.task] = dict(title=a.title, scope=a.scope, status="pending", history=[])
        return
    t = tasks[a.task]
    details = {}
    if a.command == "claim":
        if t["status"] != "pending":
            raise ValueError("Task unavailable")
        if any(other["status"] in ACTIVE
               and other["scope"] == t["scope"] for other in tasks.values()):
            raise ValueError("Conflict scope occupied")
        t.update(owner=a.owner, branch=a.branch, token=uuid.uuid4().hex,
                 status="claimed", heartbeat=now())
    else:
        if t.get("owner") != a.owner or t.get("token") != a.token:
            raise ValueError("Reservation identity mismatch")
        if t["status"] not in ALLOWED[a.command]:
            raise ValueError("Invalid transition")
        if a.command in ("submit", "block", "finish", "release", "handoff") and not (a.evidence or "").strip():
            raise ValueError("Evidence required")
        if a.command in ("finish", "release", "handoff") and not a.confirm:
            raise ValueError("Explicit reviewer/reconciliation confirmation required")
        if a.command == "submit":
            # Existing callers supply the source revision in evidence only.
            t["revision"] = a.revision or uuid.uuid4().hex
            t["explicit_revision"] = bool(a.revision)
            details["revision"] = t["revision"]
        elif a.command in ("request-changes", "finish"):
            revision = t.get("revision")
            if t.get("explicit_revision") and not (a.revision and a.reviewer):
                raise ValueError("Revision and reviewer required")
            if revision and a.revision and revision != a.revision:
                raise ValueError("Review revision mismatch")
            if a.command == "request-changes" and not (a.revision and a.reviewer and a.feedback):
                raise ValueError("Revision, reviewer and feedback required")
            # Ownership can change several times while the same review is open.
            transferred = False
            submitter = None
            for event in reversed(t["history"]):
                if event["action"] == "submit":
                    submitter = event["owner"]
                    break
                if event["action"] == "handoff":
                    transferred = True
            if transferred and (not a.reviewer or not submitter):
                raise ValueError("Reviewer and original submitter required after handoff")
            if a.reviewer and a.reviewer in (a.owner.strip(), (submitter or "").strip()):
                raise ValueError("Independent reviewer required")
            details.update(revision=revision or a.revision or uuid.uuid4().hex,
                           reviewer=a.reviewer, feedback=a.feedback or a.evidence)
            t.pop("explicit_revision", None)
            t.pop("revision", None)
        elif a.command == "handoff":
            if not a.new_owner or a.new_owner == a.owner.strip() or not (a.branch or "").strip():
                raise ValueError("Distinct new owner and destination branch required")
            details.update(previous_owner=t["owner"], previous_branch=t["branch"])
            t.update(owner=a.new_owner, branch=a.branch, token=uuid.uuid4().hex)
        elif a.command in ("block", "release"):
            t.pop("explicit_revision", None)
            t.pop("revision", None)
        t["status"] = {"start":"in_progress", "submit":"review", "block":"blocked",
                       "request-changes":"changes_requested",
                       "finish":"done", "release":"pending"}.get(a.command,t["status"])
        t["heartbeat"] = now()
    t["history"].append(dict(action=a.command, at=now(), owner=t.get("owner"),
                              branch=t.get("branch"), evidence=a.evidence, **details))
    if a.command == "release":
        for key in ("owner", "branch", "token", "heartbeat"):
            t.pop(key, None)


def run(a):
    # No changes to the caller's worktree, index, or local branches.
    with tempfile.TemporaryDirectory() as tmp:
        git(tmp, "init", "-q")
        git(tmp, "config", "user.name", "Project Keeper")
        git(tmp, "config", "user.email", "project-keeper@invalid")
        git(tmp, "remote", "add", "origin", a.remote)
        advertised = git(tmp, "ls-remote", "--refs", "origin", REF)
        if advertised:
            git(tmp, "fetch", "--no-tags", "origin", REF)
            git(tmp, "checkout", "--detach", "FETCH_HEAD")
            data = json.loads((Path(tmp)/FILE).read_text())
            if data.get("schema") != 1 or not isinstance(data.get("tasks"), dict):
                raise ValueError("Invalid register")
            if a.command == "init":
                raise ValueError("Register already exists")
        else:
            if a.command != "init":
                raise ValueError("Register absent; initialize explicitly")
            data = {"schema": 1, "tasks": {}}
        if a.command == "list":
            return data
        if a.command != "init":
            transition(data, a)
        (Path(tmp)/FILE).write_text(json.dumps(data, indent=2, sort_keys=True)+"\n")
        git(tmp, "add", FILE)
        git(tmp, "commit", "-m", "Register: "+a.command)
        # Ordinary push is an atomic fast-forward check on the server.
        # A concurrent writer on the same parent wins; the other fails.
        git(tmp, "push", "origin", "HEAD:"+REF)
        head = git(tmp, "rev-parse", "HEAD")
        git(tmp, "fetch", "--no-tags", "origin", REF)
        git(tmp, "merge-base", "--is-ancestor", head, "FETCH_HEAD")
        latest = json.loads(git(tmp, "show", "FETCH_HEAD:"+FILE))
        if a.command in ("claim", "handoff") and latest["tasks"][a.task].get("token") != data["tasks"][a.task]["token"]:
            raise ValueError("Reservation changed after push; do not start")
        return {"commit":head, "task": latest["tasks"].get(a.task)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--remote", required=True, help="Explicit project Git URL")
    p.add_argument("command", choices=["init", "list", "add", "claim", *ALLOWED])
    p.add_argument("task", nargs="?")
    for field in ("title", "scope", "owner", "branch", "token", "evidence",
                  "revision", "reviewer", "feedback", "new-owner"):
        p.add_argument("--"+field, type=str.strip if field in ("revision", "reviewer", "feedback", "new-owner") else str)
    p.add_argument("--confirm", action="store_true")
    a = p.parse_args()
    if a.command not in ("init","list") and not a.task:
        p.error("Task ID required")
    if a.command == "claim" and not (a.owner and a.branch):
        p.error("Owner and branch required")
    if a.command not in ("init","list","add","claim") and not (a.owner and a.token):
        p.error("Owner and reservation token required")
    try:
        print(json.dumps(run(a), indent=2))
    except (ValueError, KeyError, OSError) as exc:
        p.exit(1, "Register operation not confirmed: "+str(exc)+"\nRead remote state before retrying; do not start work.\n")


if __name__ == "__main__":
    main()
