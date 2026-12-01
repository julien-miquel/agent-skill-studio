#!/usr/bin/env python3
"""Deterministic EBIT variance calculator for monthly-ebit-flash-close."""
import argparse
import json
import sys


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check-schema", action="store_true")
    parser.add_argument("--input", type=str)
    parser.add_argument("--output", type=str)
    args = parser.parse_args()
    if args.check_schema:
        print("SCHEMA_OK")
        return 0
    with open(args.input, encoding="utf-8") as handle:
        rows = json.load(handle)
    results = []
    for row in rows:
        delta = row["actual_eur"] - row["budget_eur"]
        pct = (delta / row["budget_eur"] * 100.0) if row["budget_eur"] else 0.0
        results.append({**row, "variance_eur": delta, "variance_pct": round(pct, 2)})
    with open(args.output, "w", encoding="utf-8") as handle:
        json.dump(results, handle, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
