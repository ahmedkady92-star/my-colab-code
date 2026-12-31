"""Retry Google Sheets API calls on quota limits and temporary server errors.

The Sheets API allows about 60 read requests (and 60 write requests) per minute
per service account. When several workflows share the same account, a run can
hit that limit and fail with HTTP 429 even though nothing is wrong. Calls made
through `execute()` wait and try again instead of stopping the whole job.
"""
import random
import socket
import sys
import time

from googleapiclient.errors import HttpError

RETRY_STATUSES = {429, 500, 502, 503, 504}


def _status(exc):
    try:
        return int(getattr(exc, "status_code", None) or exc.resp.status)
    except Exception:
        return None


def wait_seconds(attempt, status, base=5.0, cap=65.0):
    """Seconds to wait before retry number `attempt` (1-based)."""
    if status == 429:
        # Quota is counted per minute: wait long enough for the window to reset.
        wait = min(cap, 20.0 * attempt)
    else:
        wait = min(cap, base * (2 ** (attempt - 1)))
    return wait + random.uniform(0, 2)


def execute(request, attempts=6, idempotent=True, sleep=time.sleep):
    """Run `request.execute()`, retrying on 429/5xx and network timeouts.

    For calls that add data (append), pass idempotent=False: only 429 is retried,
    because a 5xx or timeout may come after the row was already written.
    """
    for attempt in range(1, attempts + 1):
        try:
            return request.execute()
        except HttpError as exc:
            status = _status(exc)
            retryable = status in RETRY_STATUSES if idempotent else status == 429
            if not retryable or attempt == attempts:
                raise
            reason = f"HTTP {status}"
        except (socket.timeout, TimeoutError, ConnectionError) as exc:
            if not idempotent or attempt == attempts:
                raise
            status, reason = None, type(exc).__name__
        wait = wait_seconds(attempt, status)
        print(f"[sheets_retry] {reason}; retry {attempt}/{attempts - 1} in {wait:.0f}s", file=sys.stderr)
        sleep(wait)
