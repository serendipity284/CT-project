"""Pace Gemini calls from all ingredient workers in this backend process."""
from threading import Lock
from time import monotonic, sleep

from google.genai.errors import ClientError

_lock = Lock()
_next_request = 0.0


def generate_content(client, **kwargs):
    global _next_request
    for attempt in range(2):
        while True:
            with _lock:
                now = monotonic()
                delay = _next_request - now
                if delay <= 0:
                    # 12 requests/minute leaves headroom under the shared 15 RPM quota.
                    _next_request = now + 5
                    break
            sleep(delay)
        try:
            return client.models.generate_content(**kwargs)
        except ClientError as exc:
            if exc.code != 429:
                raise
            payload = exc.details if isinstance(exc.details, dict) else {}
            details = payload.get("error", payload).get("details", [])
            retry_delay = next((d.get("retryDelay") for d in details if d.get("retryDelay")), None)
            if not retry_delay:
                raise
            try:
                seconds = float(retry_delay.removesuffix("s"))
            except (ValueError, AttributeError):
                raise exc
            with _lock:
                _next_request = max(_next_request, monotonic() + seconds + 1)
            if attempt:
                raise
