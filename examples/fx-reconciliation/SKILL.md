---
name: fx-reconciliation
description: Validates and normalizes ECB and central-bank FX closing rates prior to monthly financial consolidation.
license: Apache-2.0
metadata:
  owner: treasury-ops
  version: "1.1.0"
---

# FX Rate Reconciliation

## 1. Fetch Closing Rates
1. Run `python3 scripts/check_ecb_rates.py` against `/workspace/fx_rates.csv`.
2. Compare spot closing rate against the monthly average rate across all non-EUR subsidiaries.

## 2. Anomaly Gate
- **IF** the daily FX variance exceeds `3.0%`:
  1. Pause for explicit Human-in-the-Loop Treasury approval prior to consolidation.
- **ELSE**:
  1. Publish the normalized exchange rate table for downstream financial reporting.
