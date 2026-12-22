"""Cost of monitoring from an `obs` / `obs_hotspot` Kaggle run (spec OBS-01, AC-14).

Pairs `<base>_off_<n>` with `<base>_on_<n>`, reads p95 and throughput of the Locust `Aggregated` row and the mean
CPU of the API process, and writes OBS_REPORT.md: with metrics on, p95 may rise and throughput may fall by at most
5%, and API CPU may rise by at most 5 percentage points.

    python3 performance/obs_report.py <run directory>
"""

import csv
import re
import sys
from pathlib import Path

MAX_P95_INCREASE_PERCENT = 5.0
MAX_RPS_DECREASE_PERCENT = 5.0
MAX_CPU_INCREASE_POINTS = 5.0
WARMUP_SECONDS = 6.0
_PHASE = re.compile(r"^(?P<base>.+)_(?P<mode>off|on)_(?P<index>\d+)$")


def aggregated(run_dir, phase):
    """p95 (ms), requests/s and failure count of the Aggregated row of `{phase}_stats.csv`, or None."""
    path = Path(run_dir) / f"{phase}_stats.csv"
    if not path.exists():
        return None
    with path.open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if row["Name"] == "Aggregated":
                return {"p95_ms": float(row["95%"]), "rps": float(row["Requests/s"]),
                        "requests": int(row["Request Count"]), "failures": int(row["Failure Count"])}
    return None


def mean_api_cpu(run_dir, phase):
    """Mean CPU% of the API process after the warm-up seconds, from `{phase}_resources.csv`, or None."""
    path = Path(run_dir) / f"{phase}_resources.csv"
    if not path.exists():
        return None
    values = []
    with path.open(encoding="utf-8") as stream:
        for row in csv.DictReader(stream):
            if float(row["elapsed_s"]) >= WARMUP_SECONDS and row.get("api_cpu_percent"):
                values.append(float(row["api_cpu_percent"]))
    return round(sum(values) / len(values), 1) if values else None


def pairs(phases):
    """[(base, index, off phase, on phase)] for every off/on couple, in run order."""
    found = {}
    for phase in phases:
        match = _PHASE.match(phase)
        if match:
            found.setdefault((match["base"], int(match["index"])), {})[match["mode"]] = phase
    return [(base, index, modes["off"], modes["on"])
            for (base, index), modes in found.items() if "off" in modes and "on" in modes]


def compare(off, on, cpu_off, cpu_on):
    """Differences of `on` against `off` and whether each stays inside the AC-14 limits."""
    p95_increase = round((on["p95_ms"] - off["p95_ms"]) * 100.0 / off["p95_ms"], 1) if off["p95_ms"] else None
    rps_decrease = round((off["rps"] - on["rps"]) * 100.0 / off["rps"], 1) if off["rps"] else None
    cpu_increase = None if cpu_off is None or cpu_on is None else round(cpu_on - cpu_off, 1)
    checks = {
        "p95": p95_increase is not None and p95_increase <= MAX_P95_INCREASE_PERCENT,
        "rps": rps_decrease is not None and rps_decrease <= MAX_RPS_DECREASE_PERCENT,
        "cpu": cpu_increase is None or cpu_increase <= MAX_CPU_INCREASE_POINTS,
    }
    return {"p95_increase_percent": p95_increase, "rps_decrease_percent": rps_decrease,
            "api_cpu_increase_points": cpu_increase, "checks": checks, "pass": all(checks.values())}


def build(run_dir, phases):
    rows = []
    for base, index, off_phase, on_phase in pairs(phases):
        off, on = aggregated(run_dir, off_phase), aggregated(run_dir, on_phase)
        if off is None or on is None:
            continue
        cpu_off, cpu_on = mean_api_cpu(run_dir, off_phase), mean_api_cpu(run_dir, on_phase)
        rows.append({"base": base, "index": index, "off": off, "on": on, "cpu_off": cpu_off, "cpu_on": cpu_on,
                     **compare(off, on, cpu_off, cpu_on)})
    return rows


def render(rows):
    lines = ["# Chi phí giám sát (OBS-01, AC-14)", "",
             f"Ngưỡng: p95 tăng ≤ {MAX_P95_INCREASE_PERCENT:g}%, RPS giảm ≤ {MAX_RPS_DECREASE_PERCENT:g}%, "
             f"CPU API tăng ≤ {MAX_CPU_INCREASE_POINTS:g} điểm %. Off = APP_METRICS_ENABLED=false, không ai hỏi số đo; "
             "on = bật số đo, runner hỏi /actuator/prometheus mỗi 5 s.", "",
             "| Cặp | p95 off (ms) | p95 on (ms) | p95 tăng | RPS off | RPS on | RPS giảm | CPU API off | CPU API on | "
             "CPU tăng (điểm) | Đạt |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for row in rows:
        lines.append(
            f"| {row['base']} #{row['index']} | {row['off']['p95_ms']:g} | {row['on']['p95_ms']:g} | "
            f"{row['p95_increase_percent']}% | {row['off']['rps']:.1f} | {row['on']['rps']:.1f} | "
            f"{row['rps_decrease_percent']}% | {row['cpu_off']} | {row['cpu_on']} | {row['api_cpu_increase_points']} | "
            f"{'có' if row['pass'] else 'không'} |")
    if not rows:
        lines.append("| (không có cặp off/on nào đủ dữ liệu) | | | | | | | | | | |")
    verdict = "ĐẠT" if rows and all(row["pass"] for row in rows) else "KHÔNG ĐẠT"
    lines += ["", f"Kết luận: **{verdict}**. Hai cặp lệch nhau nhiều hơn hiệu ứng cần đo thì kết quả là "
              "\"không phân biệt được\", ghi vào ADR (constitution V.4).", ""]
    return "\n".join(lines)


def write_report(run_dir):
    run_dir = Path(run_dir)
    phases = sorted({path.name[:-len("_stats.csv")] for path in run_dir.glob("*_stats.csv")})
    rows = build(run_dir, phases)
    (run_dir / "OBS_REPORT.md").write_text(render(rows), encoding="utf-8")
    return rows


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    for result in write_report(sys.argv[1]):
        print(result["base"], result["index"], "pass" if result["pass"] else "FAIL",
              result["p95_increase_percent"], result["rps_decrease_percent"], result["api_cpu_increase_points"])
