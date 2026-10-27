"""Offline quota ledger; synthetic units, no metered services or network."""

import threading
import unittest
from concurrent.futures import ThreadPoolExecutor


class Ledger:
    def __init__(self, limit=10):
        self.limit = limit
        self.spent = {}
        self.pending = {}
        self.counter = 0
        self.lock = threading.Lock()

    def reserve(self, tenant, units):
        if type(units) is not int or units <= 0:
            raise ValueError("positive integer units required")
        with self.lock:
            outstanding = sum(cost for owner, cost in self.pending.values() if owner == tenant)
            if self.spent.get(tenant, 0) + outstanding + units > self.limit:
                return None
            self.counter += 1
            self.pending[self.counter] = (tenant, units)
            return self.counter

    def settle(self, receipt, actual):
        with self.lock:
            tenant, reserved = self.pending[receipt]
            if type(actual) is not int or not 0 <= actual <= reserved:
                raise ValueError("invalid settlement")
            self.spent[tenant] = self.spent.get(tenant, 0) + actual
            del self.pending[receipt]


class ResourceLab(unittest.TestCase):
    def test_ordinary_work_and_limit(self):
        ledger = Ledger()
        receipt = ledger.reserve("a", 4)
        ledger.settle(receipt, 4)
        self.assertEqual(ledger.spent["a"], 4)
        self.assertIsNone(ledger.reserve("a", 7))

    def test_batch_cost_is_not_request_count(self):
        ledger = Ledger()
        operations, cost_each = 4, 3
        self.assertIsNone(ledger.reserve("a", operations * cost_each))
        # A weak request-count check accepts 1 although 12 work units follow.
        self.assertIsNotNone(ledger.reserve("a", 1))

    def test_tenants_have_independent_budgets(self):
        ledger = Ledger()
        self.assertIsNotNone(ledger.reserve("a", 10))
        self.assertIsNotNone(ledger.reserve("b", 10))
        self.assertIsNone(ledger.reserve("a", 1))

    def test_atomic_concurrent_reservations(self):
        ledger = Ledger()
        with ThreadPoolExecutor(max_workers=4) as pool:
            receipts = list(pool.map(lambda _: ledger.reserve("a", 3), range(8)))
        self.assertEqual(sum(r is not None for r in receipts), 3)
        self.assertEqual(sum(cost for _, cost in ledger.pending.values()), 9)

    def test_invalid_cost_does_not_refill_budget(self):
        for units in (-5, 0, True, 1.5):
            with self.subTest(units=units), self.assertRaises(ValueError):
                Ledger().reserve("a", units)

    def test_partial_work_and_uncertain_reservations(self):
        ledger = Ledger()
        receipt = ledger.reserve("a", 8)
        self.assertIsNone(ledger.reserve("a", 3))
        with self.assertRaises(ValueError):
            ledger.settle(receipt, -1)
        self.assertIn(receipt, ledger.pending)
        ledger.settle(receipt, 3)
        self.assertEqual(ledger.spent["a"], 3)
        self.assertIsNotNone(ledger.reserve("a", 7))


if __name__ == "__main__":
    unittest.main(verbosity=2)
