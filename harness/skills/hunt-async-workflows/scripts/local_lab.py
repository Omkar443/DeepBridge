"""Offline job lifecycle model with deliberate weak and correct policies."""

import unittest


class Queue:
    def __init__(self):
        self.grants = {("alice", "a")}
        self.jobs = {}
        self.effects = 0
        self.applied = set()

    def submit(self, user, tenant):
        if (user, tenant) not in self.grants:
            raise PermissionError()
        ident = len(self.jobs) + 1
        self.jobs[ident] = {"user": user, "tenant": tenant, "snapshot": True, "state": "pending"}
        return ident

    def execute(self, ident, policy="current"):
        job = self.jobs[ident]
        if job["state"] == "canceled":
            return False
        allowed = (
            job["snapshot"] if policy == "snapshot" else (job["user"], job["tenant"]) in self.grants
        )
        if not allowed:
            job["state"] = "denied"
            return False
        job["state"] = "done"
        if ident not in self.applied:
            self.effects += 1
            self.applied.add(ident)
        return True

    def retrieve(self, user, tenant, ident, vulnerable=False):
        job = self.jobs[ident]
        allowed = (job["user"], job["tenant"]) == (user, tenant) and (user, tenant) in self.grants
        if job["state"] != "done" or not (allowed or vulnerable):
            raise PermissionError()
        return "owned-canary-" + job["tenant"]


class AsyncLab(unittest.TestCase):
    def test_valid_lifecycle_and_cross_tenant_control(self):
        q = Queue()
        ident = q.submit("alice", "a")
        self.assertTrue(q.execute(ident))
        self.assertEqual(q.retrieve("alice", "a", ident), "owned-canary-a")
        with self.assertRaises(PermissionError):
            q.retrieve("bob", "b", ident)
        self.assertEqual(q.retrieve("bob", "b", ident, vulnerable=True), "owned-canary-a")

    def test_current_policy_blocks_execution(self):
        q = Queue()
        ident = q.submit("alice", "a")
        q.grants.clear()
        self.assertFalse(q.execute(ident))
        self.assertEqual(q.effects, 0)

    def test_snapshot_completion_does_not_prove_retrieval(self):
        q = Queue()
        ident = q.submit("alice", "a")
        q.grants.clear()
        self.assertTrue(q.execute(ident, policy="snapshot"))
        with self.assertRaises(PermissionError):
            q.retrieve("alice", "a", ident)

    def test_revocation_between_execute_and_download(self):
        q = Queue()
        ident = q.submit("alice", "a")
        q.execute(ident)
        q.grants.clear()
        with self.assertRaises(PermissionError):
            q.retrieve("alice", "a", ident)

    def test_cancel_and_retry_idempotency(self):
        q = Queue()
        canceled = q.submit("alice", "a")
        q.jobs[canceled]["state"] = "canceled"
        self.assertFalse(q.execute(canceled))
        ident = q.submit("alice", "a")
        q.execute(ident)
        q.execute(ident)
        self.assertEqual(q.effects, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
