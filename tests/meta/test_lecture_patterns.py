"""META TESTS - they test the *test suite* against the lecture's ideas.

  * Lifecycle order (slide 7)   : BeforeAll, BeforeEach, Test, AfterEach, ..., AfterAll
  * Fresh instance per test     : (slide 7) fields never leak between tests
  * @Disabled                   : unittest.skip
  * F.I.R.S.T. (slide 10)       : Fast, Independent, Repeatable, Self-validating
"""
import ast
import io
import random
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEST_DIRS = ["unit", "integration", "system", "acceptance"]      # (not "meta": no recursion)


# ------------------------------------------------------------------ slide 7
def make_lifecycle_probe():
    """Built inside a function so neither unittest nor pytest collects it as a real test."""

    class Probe(unittest.TestCase):
        log = []

        @classmethod
        def setUpClass(cls):
            cls.log.append("BeforeAll")

        def setUp(self):
            self.log.append("BeforeEach")

        def test_1(self):
            self.log.append("Test 1")

        def test_2(self):
            self.log.append("Test 2")

        @unittest.skip("fix after the bug is solved")          # == @Disabled
        def test_3_disabled(self):
            self.log.append("SHOULD NEVER RUN")

        def tearDown(self):
            self.log.append("AfterEach")

        @classmethod
        def tearDownClass(cls):
            cls.log.append("AfterAll")

    return Probe


class LifecycleTests(unittest.TestCase):

    def test_output_order_matches_slide_7(self):
        probe = make_lifecycle_probe()
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(probe)
        result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
        self.assertEqual(
            ["BeforeAll", "BeforeEach", "Test 1", "AfterEach",
             "BeforeEach", "Test 2", "AfterEach", "AfterAll"],
            probe.log)
        self.assertEqual(1, len(result.skipped))             # @Disabled test was skipped

    def test_each_test_gets_a_new_instance(self):
        seen = set()

        class Probe(unittest.TestCase):
            def test_a(self): seen.add(id(self))
            def test_b(self): seen.add(id(self))

        unittest.TextTestRunner(stream=io.StringIO()).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(Probe))
        self.assertEqual(2, len(seen))


# ----------------------------------------------------------------- slide 10
def _all_tests():
    loader = unittest.TestLoader()
    tests = []

    def flatten(s):
        for t in s:
            flatten(t) if isinstance(t, unittest.TestSuite) else tests.append(t)

    for d in TEST_DIRS:
        flatten(loader.discover(str(ROOT / "tests" / d), top_level_dir=str(ROOT)))
    return tests


def _run(tests):
    return unittest.TextTestRunner(stream=io.StringIO()).run(unittest.TestSuite(tests))


class FirstPrinciplesTests(unittest.TestCase):

    def test_F_fast_whole_suite_runs_in_seconds(self):
        tests = _all_tests()
        started = time.perf_counter()
        result = _run(tests)
        elapsed = time.perf_counter() - started
        self.assertTrue(result.wasSuccessful())
        self.assertGreater(result.testsRun, 80)
        self.assertLess(elapsed, 10.0, f"suite took {elapsed:.1f}s")

    def test_I_independent_passes_in_any_order(self):
        """Run the whole suite in 3 random orders (+ reversed): same verdict."""
        tests = _all_tests()
        for seed in (1, 2, 3):
            with self.subTest(f"shuffle seed {seed}"):
                shuffled = tests[:]
                random.Random(seed).shuffle(shuffled)
                self.assertTrue(_run(shuffled).wasSuccessful())
        with self.subTest("reversed"):
            self.assertTrue(_run(list(reversed(tests))).wasSuccessful())

    def test_R_repeatable_no_hidden_dependency_on_wall_clock_or_random(self):
        """Business code may read the time only through scppms/clock.py."""
        offenders = []
        for path in (ROOT / "scppms").rglob("*.py"):
            if path.name == "clock.py":
                continue
            text = path.read_text()
            for needle in ("datetime.now(", "date.today(", "time.time(", "import random"):
                if needle in text:
                    offenders.append(f"{path.relative_to(ROOT)}: {needle}")
        self.assertEqual([], offenders)

    def test_S_self_validating_every_test_asserts(self):
        """No test may rely on a human reading print() output."""
        without_assert = []
        for d in TEST_DIRS:
            for path in (ROOT / "tests" / d).glob("test_*.py"):
                tree = ast.parse(path.read_text())
                for node in ast.walk(tree):
                    if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
                        calls = {n.func.attr for n in ast.walk(node)
                                 if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
                        has_check = any(c.startswith("assert") or c in ("subTest", "fail") for c in calls)
                        has_check = has_check or any(isinstance(n, ast.Assert) for n in ast.walk(node))
                        if not has_check:
                            without_assert.append(f"{path.name}::{node.name}")
        self.assertEqual([], without_assert)


if __name__ == "__main__":
    unittest.main()
