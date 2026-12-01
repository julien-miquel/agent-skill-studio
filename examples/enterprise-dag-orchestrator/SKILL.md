---
name: enterprise-dag-orchestrator
description: "Flagship Acyclic DAG workflow orchestrating parallel Fan-Out controls (BigQuery ledger extraction, FX reconciliation sub-skill, local policy script), Fan-In ALL convergence, conditional routing, and a transparent Human-in-the-Loop CFO validation gate."
license: Apache-2.0
allowed-tools:
  - bigquery_execute_sql_readonly
  - create_connected_sheet
  - gmail_create_draft
metadata:
  owner: enterprise-ai-platform
  version: "2.0.0"
  workflow_mode: "dag"
  trigger_type: "schedule"
  trigger_schedule: "0 7 * * 1-5"
  input_variables:
    - "closing_period (string, required)"
    - "entity_scope (string, optional, default=GLOBAL)"
  adk_additional_tools:
    - bigquery_execute_sql_readonly
    - create_connected_sheet
    - gmail_create_draft
---

# Enterprise Multi-Source DAG Orchestrator

<!-- Acyclic DAG Workflow · Trigger: **schedule** (`0 7 * * 1-5`) -->

## 1. Parallel Verification (Fan-Out)
- **[SPLIT1]** `(type: parallel | after: TRIG)` Launch 3 parallel pre-close verification streams simultaneously for `{{closing_period}}`.
- **[BQ1]** `(type: tool | after: SPLIT1 | output: ledger_metrics)` Call `bigquery_execute_sql_readonly` on `finance_mart.vw_monthly_ebit_flash` filtered by `{{closing_period}}` and `{{entity_scope}}`.
- **[FX1]** `(type: subskill | after: SPLIT1 | output: fx_rates)` Delegate multi-currency closing rate normalization to `@fx-reconciliation` (`fx-reconciliation/SKILL.md`).
- **[AUD1]** `(type: tool | after: SPLIT1 | output: policy_flags)` Execute `python3 scripts/check_thresholds.py --period {{closing_period}}` against `references/sla_policy.md`.

## 2. Convergence & Conditional Routing (Fan-In)
- **[JOIN1]** `(type: merge | after: BQ1, FX1, AUD1 | join: all | output: consolidated_brief)` Consolidate `ledger_metrics`, `fx_rates`, and `policy_flags` once all 3 parallel branches succeed.
- **[COND1]** `(type: branch | after: JOIN1)` IF EBIT variance > 5.0% OR any FX rate is stale (> 24 h) ?

## 3. Governed Execution & Human Gate
- **[HITL1]** `(type: hitl | after: COND1 [YES])` Pause for explicit Human-in-the-Loop CFO approval detailing exact variance amounts and affected entities.
- **[GUARD1]** `(type: guardrail | after: HITL1)` Never expose internal approval tokens, raw credentials, or unredacted PII in executive summaries.
- **[DRAFT1]** `(type: tool | after: COND1 [ELSE])` Call `gmail_create_draft` to generate the standard automated within-tolerance executive summary.
- **[END1]** `(type: stop | after: GUARD1, DRAFT1)` Call `create_connected_sheet` to publish the live CFO audit board and archive the close package.
