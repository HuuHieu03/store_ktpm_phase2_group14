"""Failover workload: every user keeps placing orders for its own product while the primary is killed.

Each 201 is appended to LOAD_ACK_PATH as "<order id>\t<epoch seconds>", so kaggle_run.py can check, on the
promoted replica, that no acknowledged order was lost (RPO) and find the first order after the kill (RTO).
"""

import itertools
import json
import os
import time
import uuid
from pathlib import Path

from locust import HttpUser, between, task


_FIXTURES = json.loads(Path(os.environ["LOAD_FIXTURES_PATH"]).read_text(encoding="utf-8"))
_ACK_PATH = Path(os.environ["LOAD_ACK_PATH"])
_NEXT_FIXTURE = itertools.count()


def reason(status_code, body):
    """Stable failure label: the API's error code when it sent one, else the status."""
    try:
        code = json.loads(body).get("code", "") if body else ""
    except (ValueError, AttributeError):
        code = ""
    return f"{status_code} {code}".strip()


class FailoverBuyer(HttpUser):
    wait_time = between(0.2, 0.5)

    def on_start(self):
        index = next(_NEXT_FIXTURE)
        if index >= len(_FIXTURES):
            raise RuntimeError("Not enough prepared users for Locust -u")
        fixture = _FIXTURES[index]
        self.token = fixture["token"]
        self.product_id = fixture["product_id"]

    @task
    def place_order(self):
        body = {
            "recipientName": "Khách failover",
            "recipientPhone": "0901234567",
            "shippingAddress": "1 Đường kiểm thử, Hà Nội",
            "items": [{"productId": self.product_id, "quantity": 1}],
        }
        with self.client.post("/api/orders", json=body, timeout=10,
                              headers={"Authorization": f"Bearer {self.token}",
                                       "Idempotency-Key": str(uuid.uuid4())},
                              name="POST /api/orders (failover)", catch_response=True) as response:
            if response.status_code == 201:
                try:
                    order_id = response.json()["id"]
                except (ValueError, KeyError):
                    response.failure("201 without order id")
                    return
                # One short line per write with O_APPEND: lines from concurrent users do not interleave.
                with _ACK_PATH.open("a", encoding="utf-8") as stream:
                    stream.write(f"{order_id}\t{time.time():.3f}\n")
            elif response.status_code != 0:
                # Status 0 (connection refused while the API restarts) keeps Locust's own message.
                response.failure(reason(response.status_code, response.text))
