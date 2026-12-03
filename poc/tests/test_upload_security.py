from __future__ import annotations

import unittest

from upload_security import PasswordAttemptLimiter


class PasswordAttemptLimiterTests(unittest.TestCase):
    def test_locks_after_limit_and_unlocks_when_window_expires(self):
        now = [100.0]
        limiter = PasswordAttemptLimiter(
            max_attempts=3,
            window_seconds=60,
            clock=lambda: now[0],
        )

        self.assertEqual(limiter.lock_seconds("client"), 0)
        self.assertEqual(limiter.record_failure("client"), 2)
        self.assertEqual(limiter.record_failure("client"), 1)
        self.assertEqual(limiter.record_failure("client"), 0)
        self.assertGreater(limiter.lock_seconds("client"), 0)

        now[0] += 60
        self.assertEqual(limiter.lock_seconds("client"), 0)

    def test_lockout_starts_after_final_failed_attempt(self):
        now = [100.0]
        limiter = PasswordAttemptLimiter(
            max_attempts=2,
            window_seconds=60,
            clock=lambda: now[0],
        )
        limiter.record_failure("client")
        now[0] += 59
        limiter.record_failure("client")

        now[0] += 59
        self.assertGreater(limiter.lock_seconds("client"), 0)
        now[0] += 1
        self.assertEqual(limiter.lock_seconds("client"), 0)

    def test_clear_resets_attempts_for_successful_authentication(self):
        limiter = PasswordAttemptLimiter(max_attempts=2, window_seconds=60, clock=lambda: 10.0)
        limiter.record_failure("client")
        limiter.record_failure("client")

        limiter.clear("client")

        self.assertEqual(limiter.lock_seconds("client"), 0)


if __name__ == "__main__":
    unittest.main()
