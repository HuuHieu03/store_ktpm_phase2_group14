"""Metrics collection for the Kaggle runner (spec OBS-01, AC-14).

On Kaggle there is no Prometheus: the runner itself plays the monitoring tool. `MetricsScraper` asks the backend
for /actuator/prometheus every 5 s, as Prometheus does on Docker, and keeps the samples of interest in
`{phase}_metrics.csv`. Phases of the `obs` scenarios carry `_off_` or `_on_` in their name: the API runs with
APP_METRICS_ENABLED=false or true for them, and only `on` phases are scraped.
"""

import csv
import json
import re
import threading
import time
import urllib.error
import urllib.request

METRICS_URL = "http://127.0.0.1:8081/actuator/prometheus"
SCRAPE_INTERVAL_SECONDS = 5.0
# Families worth keeping from each scrape (the dashboard's O-1 to O-9); the rest is dropped to keep CSVs small.
KEPT_PREFIXES = ("http_server_requests_seconds", "hikaricp_connections", "process_cpu_usage",
                 "jvm_memory_used_bytes", "jvm_gc_pause_seconds", "tomcat_threads", "store_", "cache_gets_total")
_SAMPLE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{(.*)\})? (\S+)$")
_LABEL = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)="((?:[^"\\]|\\.)*)"')


def phase_metrics_on(phase):
    """True for an `_on_` phase, False for an `_off_` phase, None when the phase name says neither."""
    if "_on_" in phase + "_":
        return True
    if "_off_" in phase + "_":
        return False
    return None


def parse_exposition(text, prefixes=KEPT_PREFIXES):
    """(name, labels, value) of every sample whose name starts with one of `prefixes`."""
    samples = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        match = _SAMPLE.match(line)
        if not match or not match.group(1).startswith(prefixes):
            continue
        try:
            value = float(match.group(3))
        except ValueError:
            continue
        samples.append((match.group(1), dict(_LABEL.findall(match.group(2) or "")), value))
    return samples


def quantile_from_buckets(quantile, buckets):
    """Prometheus-style histogram_quantile over cumulative (upper bound, count) buckets, +Inf included."""
    ordered = sorted(buckets, key=lambda bucket: bucket[0])
    if not ordered or ordered[-1][1] <= 0:
        return None
    rank = quantile * ordered[-1][1]
    lower_bound, lower_count = 0.0, 0.0
    for upper_bound, count in ordered:
        if count >= rank:
            if upper_bound == float("inf"):
                return lower_bound
            if count == lower_count:
                return upper_bound
            return lower_bound + (upper_bound - lower_bound) * (rank - lower_count) / (count - lower_count)
        lower_bound, lower_count = upper_bound, count
    return ordered[-1][0]


class MetricsScraper(threading.Thread):
    """Scrapes the metrics endpoint every interval and appends the kept samples to a CSV."""

    def __init__(self, path, url=METRICS_URL, interval=SCRAPE_INTERVAL_SECONDS):
        super().__init__(daemon=True)
        self.path, self.url, self.interval = path, url, interval
        self.stopped = threading.Event()
        self.scrapes = 0
        self.failures = 0

    def scrape_once(self, writer, started):
        begin = time.monotonic()
        try:
            with urllib.request.urlopen(self.url, timeout=self.interval) as response:
                text = response.read().decode("utf-8")
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            self.failures += 1
            return
        scrape_ms = round((time.monotonic() - begin) * 1000, 1)
        elapsed = round(begin - started, 1)
        self.scrapes += 1
        for name, labels, value in parse_exposition(text):
            writer.writerow({"elapsed_s": elapsed, "scrape_ms": scrape_ms, "name": name,
                             "labels": json.dumps(labels, sort_keys=True), "value": value})

    def run(self):
        started = time.monotonic()
        with self.path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=["elapsed_s", "scrape_ms", "name", "labels", "value"])
            writer.writeheader()
            while True:
                self.scrape_once(writer, started)
                stream.flush()
                if self.stopped.wait(self.interval):
                    break

    def stop(self):
        self.stopped.set()
        self.join(timeout=self.interval + 10)
        return {"scrapes": self.scrapes, "failures": self.failures}
