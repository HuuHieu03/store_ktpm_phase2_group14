"""Retry workload (CONC-03 / L5): every order is sent, then sent AGAIN with the same Idempotency-Key.

This mimics a client that timed out (or lost the connection) after the server had already committed the
order, and therefore retries. All users buy one shared SKU prepared by kaggle_run.py.

- "POST /api/orders (first)": the original request. It follows the client retry rule from the ADR:
  on a network error, 503, or 409 CONCURRENT_CHANGE / REQUEST_IN_PROGRESS it resends the SAME key, at most
  3 tries with 0.5 s -> 1 s -> 2 s backoff plus jitter. Any other non-2xx is a real failure.
- "POST /api/orders (retry same key)": the duplicate. 200 + Idempotent-Replayed is correct. A 201 means the
  server created a SECOND order for the same key; it is recorded as the failure "duplicate_order".

LOAD_SEND_IDEMPOTENCY_KEY=0 omits the header (baseline: same as main, every retry is a duplicate_order);
=1 (default) sends it (expected: no duplicate_order).
"""

import itertools
import json
import os
import random
import time
import uuid
from pathlib import Path

from locust import HttpUser, between, task


_FIXTURES = json.loads(Path(os.environ["LOAD_FIXTURES_PATH"]).read_text(encoding="utf-8"))
_NEXT_FIXTURE = itertools.count()
FIRST = "POST /api/orders (first)"
RETRY = "POST /api/orders (retry same key)"
RETRYABLE_CODES = {"CONCURRENT_CHANGE", "REQUEST_IN_PROGRESS", "SERVICE_BUSY"}
BACKOFF_SECONDS = (0.5, 1.0, 2.0)
SEND_KEY = os.environ.get("LOAD_SEND_IDEMPOTENCY_KEY", "1") == "1"


def error_code(response):
    try:
        body = response.json()
    except ValueError:
        return ""
    return body.get("code", "") if isinstance(body, dict) else ""


def is_retryable(response):
    """Network error (status 0), 503, or a 409 that only says 'try again'."""
    if response.status_code in (0, 503):
        return True
    return response.status_code == 409 and error_code(response) in RETRYABLE_CODES


class RetryingBuyer(HttpUser):
    wait_time = between(0.5, 1.5)

    def on_start(self):
        index = next(_NEXT_FIXTURE)
        if index >= len(_FIXTURES):
            raise RuntimeError("Not enough prepared users for Locust -u")
        fixture = _FIXTURES[index]
        self.token = fixture["token"]
        self.product_id = fixture["product_id"]

    def post_order(self, key, name):
        body = {
            "recipientName": "Khách gửi lại",
            "recipientPhone": "0901234567",
            "shippingAddress": "1 Đường kiểm thử, Hà Nội",
            "items": [{"productId": self.product_id, "quantity": 1}],
        }
        headers = {"Authorization": f"Bearer {self.token}"}
        if SEND_KEY:
            headers["Idempotency-Key"] = key
        return self.client.post("/api/orders", json=body, headers=headers, timeout=30,
                                name=name, catch_response=True)

    @task
    def order_then_retry(self):
        key = str(uuid.uuid4())
        created = False
        for attempt, backoff in enumerate(BACKOFF_SECONDS):
            with self.post_order(key, FIRST) as response:
                if response.status_code in (200, 201):
                    created = True
                    break
                if is_retryable(response) and attempt < len(BACKOFF_SECONDS) - 1:
                    response.failure(f"retryable {response.status_code} {error_code(response)}".strip())
                    time.sleep(backoff + random.uniform(0, backoff / 2))
                    continue
                response.failure(f"failed {response.status_code} {error_code(response)}".strip())
                break
        if not created:
            return
        with self.post_order(key, RETRY) as response:
            if response.status_code == 200 and response.headers.get("Idempotent-Replayed") == "true":
                response.success()
            elif response.status_code == 201:
                response.failure("duplicate_order")
            else:
                response.failure(f"unexpected {response.status_code} {error_code(response)}".strip())
