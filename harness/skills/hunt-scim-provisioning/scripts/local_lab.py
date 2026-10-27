"""Offline SCIM-like directory. Demonstrates boundaries, not RFC conformance."""

import unittest


class Directory:
    def __init__(self):
        self.users = {
            ("a", "u1"): {"externalId": "same", "active": True, "role": "viewer"},
            ("b", "u1"): {"externalId": "same", "active": True, "role": "editor"},
        }
        self.mapping = {("a", "trusted-admins"): "admin"}

    def read(self, credential_tenant, tenant, ident):
        if credential_tenant != tenant:
            raise PermissionError()
        return dict(self.users[tenant, ident])

    def lookup(self, tenant, external):
        return [
            (t, ident)
            for (t, ident), row in self.users.items()
            if t == tenant and row["externalId"] == external
        ]

    def patch(self, credential_tenant, tenant, ident, changes):
        self.read(credential_tenant, tenant, ident)
        if not set(changes) <= {"active", "externalId"}:
            raise PermissionError()
        self.users[tenant, ident].update(changes)

    def sync_group(self, tenant, ident, group, source_admin=False):
        if not source_admin:
            raise PermissionError()
        role = self.mapping.get((tenant, group), "viewer")
        self.users[tenant, ident]["role"] = role


class ProvisioningLab(unittest.TestCase):
    def test_tenant_scope_with_colliding_resource_ids(self):
        d = Directory()
        self.assertEqual(d.read("a", "a", "u1")["role"], "viewer")
        with self.assertRaises(PermissionError):
            d.read("a", "b", "u1")

    def test_external_id_is_not_global_identity(self):
        d = Directory()
        self.assertEqual(d.lookup("a", "same"), [("a", "u1")])
        self.assertEqual(d.lookup("b", "same"), [("b", "u1")])

    def test_rejected_patch_does_not_partially_change_role(self):
        d = Directory()
        with self.assertRaises(PermissionError):
            d.patch("a", "a", "u1", {"active": False, "role": "admin"})
        self.assertTrue(d.read("a", "a", "u1")["active"])
        self.assertEqual(d.read("a", "a", "u1")["role"], "viewer")

    def test_group_name_requires_trusted_mapping(self):
        d = Directory()
        with self.assertRaises(PermissionError):
            d.sync_group("a", "u1", "trusted-admins")
        d.sync_group("a", "u1", "trusted-admins", source_admin=True)
        self.assertEqual(d.read("a", "a", "u1")["role"], "admin")
        d.sync_group("b", "u1", "trusted-admins", source_admin=True)
        self.assertEqual(d.read("b", "b", "u1")["role"], "viewer")

    def test_deactivation_and_tenant_isolation(self):
        d = Directory()
        d.patch("a", "a", "u1", {"active": False})
        self.assertFalse(d.read("a", "a", "u1")["active"])
        self.assertTrue(d.read("b", "b", "u1")["active"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
