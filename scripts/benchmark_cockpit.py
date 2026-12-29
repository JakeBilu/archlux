"""Measure all full project audits in rotating order, excluding file reads.

Run from the checkout with `python -m scripts.benchmark_cockpit`.
The default is twenty measured calls per preset after one warm-up per file.
"""

import argparse
import json
import statistics
import time
from pathlib import Path

from archlux.project_cockpit import GATES, PROJECT_PRESETS, audit_project


def measure(runs=20):
    if type(runs) is not int or not 1 <= runs <= 1000:
        raise ValueError("Supply 1–1000 runs per project")
    examples = Path(__file__).resolve().parents[1] / "docs" / "examples"
    names = list(PROJECT_PRESETS)
    specs = {k: json.loads((examples/f"project-{k}.json").read_text(encoding="utf-8")) for k in names}
    reference = {k: audit_project(specs[k]) for k in names}
    timings = {k: [] for k in names}
    for key, receipt in reference.items():
        if receipt["metrics"].get("gates_run") != len(GATES) or any(
                v["code"] == "INVALID_SPEC" for v in receipt["violations"]):
            raise ValueError(f"Incomplete preset {key}")
    for i in range(runs):
        start = i % len(names)
        for k in names[start:]+names[:start]:
            t0 = time.perf_counter_ns()
            report = audit_project(specs[k])
            timings[k].append((time.perf_counter_ns()-t0)/1e6)
            if report != reference[k]:
                raise ValueError(f"Non-deterministic project receipt on {k} run {i+1}")
    return {k: dict(gates=len(GATES), checks=reference[k]["metrics"]["check_count"], runs=runs,
                    status=reference[k]["status"], median_ms=statistics.median(times),
                    min_ms=min(times), max_ms=max(times)) for k, times in timings.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=20, help="Measured runs per preset")
    args = parser.parse_args()
    results = measure(args.runs)
    print(json.dumps(results, indent=2, allow_nan=False))
    return int(any(entry["median_ms"] >= 120 for entry in results.values()))


if __name__ == "__main__":
    raise SystemExit(main())
