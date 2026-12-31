import unittest

import httplib2
from googleapiclient.errors import HttpError

from tools import sheets_retry


def http_error(status):
    return HttpError(httplib2.Response({"status": status}), b"{}", uri="https://sheets.googleapis.com/x")


class FakeRequest:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def execute(self):
        self.calls += 1
        item = self.outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class SheetsRetryTest(unittest.TestCase):
    def setUp(self):
        self.waits = []

    def run_req(self, outcomes, **kw):
        req = FakeRequest(outcomes)
        return req, sheets_retry.execute(req, sleep=self.waits.append, **kw)

    def test_success_first_try(self):
        req, out = self.run_req([{"ok": 1}])
        self.assertEqual(out, {"ok": 1})
        self.assertEqual(req.calls, 1)
        self.assertEqual(self.waits, [])

    def test_retries_quota_429_then_succeeds(self):
        req, out = self.run_req([http_error(429), http_error(429), {"values": []}])
        self.assertEqual(out, {"values": []})
        self.assertEqual(req.calls, 3)
        self.assertGreaterEqual(self.waits[0], 20)  # waits for the per-minute window

    def test_retries_502(self):
        req, out = self.run_req([http_error(502), {"ok": 1}])
        self.assertEqual(req.calls, 2)

    def test_does_not_retry_403(self):
        req = FakeRequest([http_error(403), {"ok": 1}])
        with self.assertRaises(HttpError):
            sheets_retry.execute(req, sleep=self.waits.append)
        self.assertEqual(req.calls, 1)

    def test_gives_up_after_attempts(self):
        req = FakeRequest([http_error(429)] * 3)
        with self.assertRaises(HttpError):
            sheets_retry.execute(req, attempts=3, sleep=self.waits.append)
        self.assertEqual(req.calls, 3)
        self.assertEqual(len(self.waits), 2)

    def test_append_not_retried_on_5xx(self):
        req = FakeRequest([http_error(503), {"ok": 1}])
        with self.assertRaises(HttpError):
            sheets_retry.execute(req, idempotent=False, sleep=self.waits.append)
        self.assertEqual(req.calls, 1)

    def test_append_retried_on_429(self):
        req, out = self.run_req([http_error(429), {"ok": 1}], idempotent=False)
        self.assertEqual(req.calls, 2)

    def test_wait_capped(self):
        self.assertLessEqual(sheets_retry.wait_seconds(10, 429), 67)
        self.assertLessEqual(sheets_retry.wait_seconds(10, 500), 67)


if __name__ == "__main__":
    unittest.main()
