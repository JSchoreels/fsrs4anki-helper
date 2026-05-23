import time
from collections import OrderedDict
from contextlib import contextmanager


class RescheduleBenchmark:
    def __init__(self, now=time.perf_counter):
        self._now = now
        self._started_at = now()
        self._timings = OrderedDict()
        self._counts = OrderedDict()

    @contextmanager
    def measure(self, name: str):
        started_at = self._now()
        try:
            yield
        finally:
            self._timings[name] = self._timings.get(name, 0.0) + (
                self._now() - started_at
            )

    def set_count(self, name: str, value: int):
        self._counts[name] = value

    def summary(self) -> str:
        elapsed = self._now() - self._started_at
        fields = [f"total={elapsed:.3f}s"]
        fields.extend(f"{name}={value}" for name, value in self._counts.items())
        fields.extend(
            f"{name}={elapsed_seconds:.3f}s"
            for name, elapsed_seconds in self._timings.items()
        )
        return " ".join(fields)
