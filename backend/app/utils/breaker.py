"""A tiny in-process circuit breaker: after repeated failures, stop calling for a short while."""
import time


class Breaker:
    def __init__(self, name: str, max_failures: int = 5, reset_seconds: float = 30.0):
        self.name, self.max_failures, self.reset_seconds = name, max_failures, reset_seconds
        self.failures, self.opened_at = 0, 0.0

    def is_open(self) -> bool:
        return self.failures >= self.max_failures and time.monotonic() - self.opened_at < self.reset_seconds

    def success(self) -> None:
        self.failures = 0

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= self.max_failures:
            self.opened_at = time.monotonic()


WHATSAPP = Breaker("whatsapp", max_failures=5, reset_seconds=60)
SARVAM = Breaker("sarvam_stt", max_failures=5, reset_seconds=30)