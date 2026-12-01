---
name: monthly-ebit-flash-close
description: Automates the D+4 monthly Flash Sales and EBIT close workflow across BigQuery ledgers, FX reconciliation, Connected Sheets dashboards, and executive email drafts.
license: Apache-2.0
metadata:
  owner: fpna-automation
  version: "1.2.0"
  adk_additional_tools:
    - bigquery_execute_sql_readonly
    - create_connected_sheet
    - gmail_create_draft
---

# Monthly Flash Sales & EBIT Close (D+4 Workflow)

## 1. Pre-flight & Period Validation
1. Identify the target `closing_period` (`YYYY-MM`) and `entity_scope` (default: `GLOBAL`).
2. Read `references/accounting_thresholds.md` to load materiality thresholds per region.
3. Run `python3 scripts/compute_variance.py --check-schema` to validate the local schema contract.
4. Never expose internal approval tokens in executive messages.

## 2. FX Rate Reconciliation
1. Delegate multi-currency normalization to `@fx-reconciliation` (`fx-reconciliation/SKILL.md`) for non-EUR subsidiaries.
2. If any subsidiary exchange rate is missing or stale (>24h), **STOP** and alert the controller before querying BigQuery.

## 3. BigQuery Ledger Extraction & Variance Calculation
1. Call `bigquery_execute_sql_readonly` on `finance_mart.vw_monthly_ebit_flash` filtered by `closing_period`.
2. Save the query output and execute `python3 scripts/compute_variance.py --input /workspace/ebit_raw.json --output /workspace/ebit_variance.json`.

## 4. Conditional Variance Routing
- **IF** any Business Unit shows `abs(ebit_variance_pct) > 5.0%` OR `abs(ebit_variance_eur) > 250000`:
  1. Call `bigquery_execute_sql_readonly` on `finance_mart.vw_gl_anomalies`.
  2. Flag the Business Unit as `CRITICAL_VARIANCE` in the executive summary.
- **ELSE**:
  1. Mark the Business Unit as `WITHIN_TOLERANCE`.

## 5. Connected Sheet & Executive Validation
1. Call `create_connected_sheet` to publish the live 4-section BigQuery dashboard for FP&A reviewers.
2. Call `gmail_create_draft` addressed to the CFO distribution list attaching the Connected Sheet link.
3. Pause for explicit Human-in-the-Loop approval before finalizing the close status.
