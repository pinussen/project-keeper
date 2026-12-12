import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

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
