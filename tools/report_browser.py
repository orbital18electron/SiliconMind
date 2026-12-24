"""Summarize paired browser searches from web/benchmark-browser.mjs."""

import json
import random
import sys
from pathlib import Path
from statistics import mean, median


def summarize(path):
    methods = ("greedy", "anneal", "multi", "adaptive", "gasa-064")
    blocks = {}
    for line in path.read_text().splitlines():
        record = json.loads(line)
        cfg = record["config"]
        key = (cfg["seed"], cfg["start"])
        rows = {row["method"]: row for row in record["rows"]}
        if key in blocks or set(rows) != set(methods) or len(record["rows"]) != 5:
            raise ValueError("Duplicate or incomplete block")
        blocks[key] = rows
    keys = [(s, p) for s in range(130001, 130028) for p in range(301, 304)]
    if set(blocks) != set(keys):
        raise ValueError("Unexpected circuit or start seeds")
    ordered = [blocks[key] for key in keys]
    print("Method | mean score | median ms | GASA wins | paired gain [95% interval]")
    for method in methods:
        gains = [
            100 * (1 - b["gasa-064"]["score"] / b[method]["score"]) for b in ordered
        ]
        circuits = [mean(gains[i : i + 3]) for i in range(0, len(gains), 3)]
        rng = random.Random(130)
        samples = sorted(sum(rng.choices(circuits, k=27)) / 27 for _ in range(10000))
        print(
            method,
            f"{mean(b[method]['score'] for b in ordered):.5f}",
            f"{median(b[method]['elapsed'] for b in ordered):.1f}",
            sum(x > 0 for x in gains),
            f"{mean(gains):+.2f}% [{samples[249]:+.2f}, {samples[9749]:+.2f}]",
        )


if __name__ == "__main__":
    summarize(Path(sys.argv[1]))
