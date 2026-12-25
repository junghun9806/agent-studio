"""Local budget tests with a synthetic monotonic clock and no provider."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import unittest

from .budgets import Budget, Problem, validate_limits


class BudgetTests(unittest.TestCase):
    def test_limit_validation_and_isolation(self):
        for invalid in [None, [], {"tokens": True}, {"seconds": 0}, {"depth": 1.5},
                        {"registrations": 33}, {"manager": True}]:
            with self.assertRaises(Problem):
                validate_limits(invalid)
        limits = {"concurrent": 1}
        budget = Budget(limits, ["owner"])
        limits["concurrent"] = 3
        budget.snapshot()["limits"]["concurrent"] = 2
        budget.reserve("a", "owner")
        with self.assertRaises(Problem):
            budget.reserve("b", "owner")

    def test_simultaneous_branches_share_capacity_and_charges(self):
        budget = Budget({"concurrent": 3, "registrations": 3, "tokens": 8}, ["root"])
        budget.reserve("a", "root")
        budget.reserve("b", "root")
        barrier = Barrier(8)

        def sibling(i):
            barrier.wait()
            try:
                budget.reserve(str(i), "ab"[i % 2])
                return True
            except Problem:
                return False
            finally:
                budget.charge(1)

        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(sibling, range(8))), 1)
        snapshot = budget.snapshot()
        self.assertEqual(snapshot["tokens"], 8)
        self.assertEqual(snapshot["registrations"], 3)
        self.assertEqual(snapshot["concurrent"], 3)
        self.assertTrue(budget.expired())

    def test_depth_survives_parent_release(self):
        budget = Budget({"depth": 2}, ["root"])
        budget.reserve("a", "root")
        budget.reserve("b", "a")
        budget.release("a")
        budget.release("a")
        for agent, parent in [("c", "b"), ("c", "a"), ("c", "unknown"),
                              ("b", "root"), ("root", "b")]:
            with self.assertRaises(Problem):
                budget.reserve(agent, parent)
        self.assertEqual(budget.snapshot()["registrations"], 2)
        self.assertEqual(budget.snapshot()["depth"], 2)

    def test_resume_keeps_cumulative_limits(self):
        now = 10
        limits = dict(seconds=10, registrations=1, tokens=10)
        first = Budget(limits, clock=lambda: now)
        first.reserve("a", "owner")
        first.charge(4)
        first.release("a")
        now += 6
        checkpoint = first.snapshot()
        now += 100
        resumed = Budget(limits, clock=lambda: now)
        resumed.restore(checkpoint)
        self.assertEqual(resumed.snapshot(), checkpoint)
        resumed.check()
        with self.assertRaises(Problem):
            resumed.reserve("b", "owner")
        with self.assertRaises(Problem):
            resumed.restore(checkpoint)
        with self.assertRaises(Problem):
            Budget({**limits, "tokens": 11}).restore(checkpoint)
        now += 4
        with self.assertRaises(Problem):
            resumed.check()

    def test_missing_usage_survives_resume(self):
        first = Budget({})
        first.charge(None)
        first.charge(1)
        resumed = Budget({})
        checkpoint = first.snapshot()
        for failed in ({}, dict(checkpoint, tokens=-1), dict(checkpoint, seconds=float("nan"))):
            with self.assertRaises(Problem):
                resumed.restore(failed)
        resumed.restore(checkpoint)
        self.assertTrue(resumed.expired())
        with self.assertRaises(Problem):
            resumed.reserve("a", "owner")

    def test_usage_fail_closed_and_late_responses(self):
        budget = Budget({"tokens": 3})
        budget.account({"usage": {"input": 2, "output": 1}})
        with self.assertRaises(Problem):
            budget.reserve("a", "root")
        budget.account({"usage": {"total": 2}})
        self.assertEqual(budget.snapshot()["tokens"], 5)
        for usage in (None, {}, {"total": True}, {"total": -1}, {"input": -1, "output": 3}):
            budget = Budget({})
            budget.account({"usage": usage})
            with self.assertRaises(Problem):
                budget.check()
            self.assertTrue(budget.snapshot()["missing_usage"])
