"""Offline contract and operation-sequence examples; no third-party packages."""

import json
import unittest


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


class API:
    def __init__(self):
        self.rows = {}
        self.counter = 0

    def create(self, actor, body):
        if set(body) != {"name"} or not isinstance(body["name"], str) or not body["name"]:
            raise ValueError("invalid creation contract")
        self.counter += 1
        ident = f"object-{self.counter}"
        self.rows[ident] = {"owner": actor, "name": body["name"]}
        return {"id": ident}

    def read(self, actor, ident, vulnerable=False):
        row = self.rows.get(ident)
        if row is None:
            return 404, {}
        if row["owner"] != actor and not vulnerable:
            return 403, {}
        return 200, dict(row)

    def update(self, actor, ident, body, vulnerable=False):
        if self.read(actor, ident)[0] != 200:
            return 403
        if not vulnerable and (set(body) != {"name"} or not isinstance(body["name"], str)):
            return 400
        self.rows[ident].update(body)
        return 200


class ContractLab(unittest.TestCase):
    def test_realistic_sequence(self):
        api = API()
        ident = api.create("alice", {"name": "canary"})["id"]
        self.assertEqual(api.read("alice", ident)[0], 200)
        self.assertEqual(api.update("alice", ident, {"name": "changed"}), 200)
        self.assertEqual(api.read("alice", ident)[1]["name"], "changed")
        del api.rows[ident]
        self.assertEqual(api.read("alice", ident)[0], 404)

    def test_object_authorization(self):
        api = API()
        ident = api.create("alice", {"name": "private-canary"})["id"]
        self.assertEqual(api.read("bob", ident)[0], 403)
        self.assertEqual(api.read("bob", ident, vulnerable=True)[1]["name"], "private-canary")

    def test_property_authorization(self):
        api = API()
        ident = api.create("alice", {"name": "canary"})["id"]
        self.assertEqual(api.update("alice", ident, {"owner": "bob"}), 400)
        self.assertEqual(api.rows[ident]["owner"], "alice")
        self.assertEqual(api.update("alice", ident, {"owner": "bob"}, vulnerable=True), 200)
        self.assertEqual(api.read("bob", ident)[0], 200)

    def test_missing_null_type_unknown(self):
        for body in ({}, {"name": None}, {"name": []}, {"name": "x", "role": "admin"}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                API().create("alice", body)

    def test_duplicate_parser_differential(self):
        raw = '{"role":"viewer","role":"admin"}'
        self.assertEqual(json.loads(raw)["role"], "admin")
        with self.assertRaises(ValueError):
            json.loads(raw, object_pairs_hook=unique_object)
        # Different decoding is a lead; this test alone does not prove impact.


if __name__ == "__main__":
    unittest.main(verbosity=2)
