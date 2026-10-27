"""Offline policy lab. No network, production data, or external dependencies."""

import unittest
from dataclasses import dataclass, field


@dataclass
class Policy:
    roles: dict = field(default_factory=lambda: {("alice", "a"): "editor", ("bob", "b"): "editor"})
    owners: dict = field(default_factory=lambda: {"doc": "a"})
    shares: set = field(default_factory=set)
    disabled: set = field(default_factory=set)

    def allows(self, user, tenant, obj, action, credential_role="editor", stale=False):
        if user in self.disabled:
            return False
        owner = self.owners[obj]
        role = credential_role if stale else self.roles.get((user, tenant))
        member = tenant == owner and role is not None
        if action == "read":
            return member or (user, obj) in self.shares
        if action == "edit":
            return member and role == "editor"
        return False


class LifecycleLab(unittest.TestCase):
    def test_membership_controls(self):
        p = Policy()
        self.assertTrue(p.allows("alice", "a", "doc", "edit"))
        self.assertFalse(p.allows("bob", "b", "doc", "read"))
        self.assertFalse(p.allows("bob", "a", "doc", "read"))

    def test_old_credential_after_removal(self):
        p = Policy()
        del p.roles["alice", "a"]
        self.assertTrue(p.allows("alice", "a", "doc", "edit", stale=True))
        self.assertFalse(p.allows("alice", "a", "doc", "edit"))

    def test_downgrade_is_operation_specific(self):
        p = Policy()
        p.roles["alice", "a"] = "viewer"
        self.assertTrue(p.allows("alice", "a", "doc", "read"))
        self.assertFalse(p.allows("alice", "a", "doc", "edit"))
        self.assertTrue(p.allows("alice", "a", "doc", "edit", stale=True))

    def test_explicit_sharing_is_not_a_false_positive(self):
        p = Policy()
        p.shares.add(("bob", "doc"))
        self.assertTrue(p.allows("bob", "b", "doc", "read"))
        self.assertFalse(p.allows("bob", "b", "doc", "edit"))
        p.shares.clear()
        self.assertFalse(p.allows("bob", "b", "doc", "read"))

    def test_transfer_and_disable(self):
        p = Policy()
        p.owners["doc"] = "b"
        self.assertFalse(p.allows("alice", "a", "doc", "read"))
        self.assertTrue(p.allows("bob", "b", "doc", "edit"))
        p.disabled.add("bob")
        self.assertFalse(p.allows("bob", "b", "doc", "read"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
