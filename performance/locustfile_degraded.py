"""Degraded-mode workload (spec L9 AC-7): customers browse the catalog and place orders while the runner
kills the primary MySQL for a while.

Every request is appended to LOAD_EVENTS_PATH as "<epoch seconds>\t<catalog|order>\t<1|0>", so kaggle_run.py
can compute the success rate of catalog reads inside the outage window exactly.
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
_EVENTS_PATH = Path(os.environ["LOAD_EVENTS_PATH"])
_NEXT_FIXTURE = itertools.count()
# Enough distinct keywords that most searches miss the page cache and need the database.
_WORDS = ("ban", "phim", "chuot", "tai", "nghe", "laptop", "man", "hinh", "loa", "sac", "cap", "load", "san",
          "pham", "mau", "kb", "ms", "tai-rieng")


def record(kind, ok):
    # One short line per request with O_APPEND: concurrent users do not interleave.
    with _EVENTS_PATH.open("a", encoding="utf-8") as events:
        events.write(f"{time.time():.3f}\t{kind}\t{1 if ok else 0}\n")


class DegradedCustomer(HttpUser):
    wait_time = between(0.2, 0.6)

    def on_start(self):
        index = next(_NEXT_FIXTURE)
        if index >= len(_FIXTURES):
            raise RuntimeError("Not enough prepared users for Locust -u")
        fixture = _FIXTURES[index]
        self.token = fixture["token"]
        self.own_product_id = fixture["product_id"]
        self.public_product_ids = fixture["public_product_ids"]

    def _get(self, path, name):
        with self.client.get(path, name=name, timeout=10, catch_response=True) as response:
            ok = response.status_code == 200
            if not ok:
                response.failure(f"{response.status_code}")
            record("catalog", ok)

    @task(4)
    def search(self):
        keyword = f"{random.choice(_WORDS)}{random.randint(0, 999)}"
        self._get(f"/api/products/search?q={keyword}&page=0&size=10", "GET /api/products/search")

    @task(2)
    def detail(self):
        self._get(f"/api/products/{random.choice(self.public_product_ids)}", "GET /api/products/{id}")

    @task(1)
    def place_order(self):
        body = {"recipientName": "Khách giảm cấp", "recipientPhone": "0901234567",
                "shippingAddress": "1 Đường kiểm thử, Hà Nội",
                "items": [{"productId": self.own_product_id, "quantity": 1}]}
        with self.client.post("/api/orders", json=body, timeout=10, name="POST /api/orders",
                              headers={"Authorization": f"Bearer {self.token}",
                                       "Idempotency-Key": str(uuid.uuid4())},
                              catch_response=True) as response:
            ok = response.status_code == 201
            if not ok:
                response.failure(f"{response.status_code}")
            record("order", ok)
