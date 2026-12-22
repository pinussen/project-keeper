import json
import pathlib
import subprocess
import sys
import tempfile
import unittest
from argparse import Namespace

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
import task_register

CLI = pathlib.Path(__file__).resolve().parents[1] / "scripts/task_register.py"


class RegisterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.remote = str(pathlib.Path(self.tmp.name) / "remote.git")
        subprocess.run(["git", "init", "--bare", self.remote], check=True, capture_output=True)
        self.call("init")
        self.call("add", "A", "--title", "A", "--scope", "same")
        self.call("add", "B", "--title", "B", "--scope", "same")

    def cmd(self, *args):
        return [sys.executable, str(CLI), "--remote", self.remote, *args]

    def call(self, *args, ok=True):
        p = subprocess.run(self.cmd(*args), capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stderr)
        return json.loads(p.stdout) if ok else None

    def claim(self, task="A", owner="one"):
        return self.call("claim", task, "--owner", owner, "--branch", "work/"+owner)["task"]

    def test_lifecycle_and_conflicts(self):
        t = self.claim()
        identity = ("--owner", "one", "--token", t["token"])
        self.call("claim", "B", "--owner", "two", "--branch", "work/two", ok=False)
        self.call("start", "A", "--owner", "one", "--token", "bad", ok=False)
        self.call("start", "A", *identity)
        self.call("heartbeat", "A", *identity)
        self.call("submit", "A", *identity, "--evidence", "PR and tests")
        self.call("finish", "A", *identity, "--evidence", "review", ok=False)
        self.call("finish", "A", *identity, "--confirm", "--evidence", "review")
        self.claim("B", "two")

    def test_existing_schema_one_review(self):
        original = dict(action="submit", owner="one", branch="work/a",
                        at="2026-01-01T00:00:00Z", evidence="tested r1")
        task = dict(title="A", scope="same", status="review", owner="one",
                    token="existing", branch="work/a", heartbeat=original["at"],
                    history=[original.copy()])
        data = {"schema": 1, "tasks": {"A": task}}
        args = Namespace(command="request-changes", task="A", owner="one",
                         token="existing", reviewer="peer", revision="r1",
                         feedback="add coverage", evidence=None)
        task_register.transition(data, args)
        args.command = "start"
        task_register.transition(data, args)
        self.assertEqual(task["status"], "in_progress")
        self.assertEqual(task["token"], "existing")
        self.assertEqual(task["history"][0], original)
        self.assertEqual(task["history"][1]["revision"], "r1")

    def test_submitter_cannot_approve_after_handoff(self):
        old = ("--owner", "one", "--token", self.claim()["token"])
        self.call("start", "A", *old)
        self.call("submit", "A", *old, "--revision", "r1", "--evidence", "tested")
        moved = self.call("handoff", "A", *old, "--new-owner", "two", "--branch",
                          "work/two", "--confirm", "--evidence", "stopped")["task"]
        finish = ("finish", "A", "--owner", "two", "--token", moved["token"],
                  "--revision", "r1", "--confirm", "--evidence", "verified")
        for reviewer in ("one", "two"):
            self.call(*finish, "--reviewer", reviewer, ok=False)
        self.assertEqual(self.call("list")["tasks"]["A"], moved)
        self.assertEqual(self.call(*finish, "--reviewer", "peer")["task"]["status"], "done")

    def test_review_rounds_and_transfer(self):
        token = self.claim()["token"]
        old = ("--owner", "one", "--token", token)
        review = ("--reviewer", "peer", "--revision", "r1")
        self.call("start", "A", *old)
        self.call("submit", "A", *old, "--revision", "r1", "--evidence", "tests")
        self.call("request-changes", "A", *old, *review, "--feedback", " ", ok=False)
        self.call("request-changes", "A", *old, *review, "--feedback", "add test")
        task = self.call("list")["tasks"]["A"]
        self.assertEqual((task["status"], task["token"]), ("changes_requested", token))
        self.call("claim", "B", "--owner", "two", "--branch", "work/two", ok=False)
        self.call("start", "A", *old)
        self.call("submit", "A", *old, "--revision", "r2", "--evidence", "retested")
        transfer = ("handoff", "A", *old, "--new-owner", "two", "--branch", "work/two",
                    "--evidence", "stopped, pushed r2")
        self.call(*transfer, ok=False)
        moved = self.call(*transfer, "--confirm")["task"]
        self.assertNotEqual(token, moved["token"])
        self.assertEqual(moved["history"][-1]["previous_owner"], "one")
        new = ("--owner", "two", "--token", moved["token"])
        finish = ("--confirm", "--evidence", "passed")
        self.call("finish", "A", *old, *finish, "--reviewer", "peer", "--revision", "r2", ok=False)
        self.call("finish", "A", *new, *finish, *review, ok=False)
        done = self.call("finish", "A", *new, *finish, "--reviewer", "peer", "--revision", "r2")["task"]
        decisions = [e for e in done["history"] if "feedback" in e]
        self.assertEqual([(e["revision"], e["feedback"], e["owner"]) for e in decisions],
                         [("r1", "add test", "one"), ("r2", "passed", "two")])
        self.assertTrue(all(e["at"] and e["reviewer"] == "peer" for e in decisions))

    def test_concurrent_claim(self):
        procs = [subprocess.Popen(self.cmd("claim", task, "--owner", task,
                  "--branch", "work/"+task), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                 for task in ("A","B")]
        for p in procs:
            p.communicate(timeout=30)
        self.assertEqual(sum(p.returncode == 0 for p in procs), 1)
        state = self.call("list")
        self.assertEqual(sum(t["status"] == "claimed" for t in state["tasks"].values()), 1)

    def test_release_requires_evidence(self):
        t = self.claim()
        identity = ("--owner", "one", "--token", t["token"])
        self.call("block", "A", *identity, "--evidence", "timeout")
        self.call("release", "A", *identity, "--confirm", ok=False)
        self.call("release", "A", *identity, "--confirm", "--evidence", "stopped and preserved")
        new = self.claim()
        self.assertNotEqual(t["token"], new["token"])
        self.call("start", "A", *identity, ok=False)


if __name__ == "__main__":
    unittest.main()
