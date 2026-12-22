"""Busy-primary workload (spec L9 AC-10): searchers with ever-changing keywords keep the database busy
(each search scans the products table and misses the page cache) while buyers place orders.

With the read replica off, searches and orders compete on the primary; with it on, searches run on the
replica. The runner compares the p95 of "POST /api/orders" between the two.
"""

import itertools
import json
import os
import random
import uuid
from pathlib import Path

from locust import HttpUser, between, constant, task

_FIXTURES = json.loads(Path(os.environ["LOAD_FIXTURES_PATH"]).read_text(encoding="utf-8"))
_NEXT_FIXTURE = itertools.count()
_SEARCHERS = int(os.environ.get("LOAD_SEARCHERS", "20"))
_BUYERS = int(os.environ.get("LOAD_BUYERS", "10"))
# Same vocabulary as the SEED- products the runner inserts.
_WORDS = os.environ.get("LOAD_SEED_WORDS", "alpha").split(",")


class Searcher(HttpUser):
    fixed_count = _SEARCHERS
    wait_time = constant(0.05)

    @task
    def search(self):
        keyword = f"{random.choice(_WORDS)} {random.randint(0, 99)}"
        self.client.get(f"/api/products/search?q={keyword}&page=0&size=20", timeout=30,
                        name="GET /api/products/search (busy)")


class Buyer(HttpUser):
    fixed_count = _BUYERS
    wait_time = between(0.2, 0.5)

    def on_start(self):
        index = next(_NEXT_FIXTURE)
        if index >= len(_FIXTURES):
            raise RuntimeError("Not enough prepared users for the buyers")
        fixture = _FIXTURES[index]
        self.token = fixture["token"]
        self.own_product_id = fixture["product_id"]

    @task
    def place_order(self):
        body = {"recipientName": "Khách bận", "recipientPhone": "0901234567",
                "shippingAddress": "1 Đường kiểm thử, Hà Nội",
                "items": [{"productId": self.own_product_id, "quantity": 1}]}
        self.client.post("/api/orders", json=body, timeout=30, name="POST /api/orders",
                         headers={"Authorization": f"Bearer {self.token}", "Idempotency-Key": str(uuid.uuid4())})
