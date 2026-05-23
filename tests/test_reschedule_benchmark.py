import importlib.util
from pathlib import Path
import unittest


module_path = Path(__file__).resolve().parents[1] / "schedule" / "reschedule_benchmark.py"
spec = importlib.util.spec_from_file_location("reschedule_benchmark", module_path)
reschedule_benchmark = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reschedule_benchmark)
RescheduleBenchmark = reschedule_benchmark.RescheduleBenchmark


class FakeClock:
    def __init__(self, *values):
        self._values = list(values)

    def __call__(self):
        return self._values.pop(0)


class TestRescheduleBenchmark(unittest.TestCase):
    def test_summary_reports_counts_and_timings(self):
        clock = FakeClock(0.0, 1.0, 1.4, 2.0)
        benchmark = RescheduleBenchmark(now=clock)

        benchmark.set_count("eligible_cards", 10)
        with benchmark.measure("card_query"):
            pass

        self.assertEqual(
            benchmark.summary(),
            "total=2.000s eligible_cards=10 card_query=0.400s",
        )

    def test_repeated_measurements_are_accumulated(self):
        clock = FakeClock(0.0, 1.0, 1.2, 2.0, 2.3, 3.0)
        benchmark = RescheduleBenchmark(now=clock)

        with benchmark.measure("card_loop"):
            pass
        with benchmark.measure("card_loop"):
            pass

        self.assertEqual(benchmark.summary(), "total=3.000s card_loop=0.500s")


if __name__ == "__main__":
    unittest.main()
