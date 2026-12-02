---
name: agent-skill-studio
description: Visual Acyclic DAG Editor, Dry-Run Simulator, Multi-Source Connector Hub, and 4-Pillar Skill Sprawl Governance Workbench for agentskills.io (SKILL.md + .zip) and Google Cloud Agent Registry. Use when inspecting, authoring, simulating, governing, or publishing agent skills.
license: Apache-2.0
metadata:
  author: "Julien MIQUEL <julienmiquel@google.com>"
  owner: "julienmiquel@google.com"
  team: agent-platform
  version: "1.0.0"
  last_reviewed: "2026-12-01"
  lifecycle: active
---

# Agent Skill Studio

A standalone, zero-CDN workbench for visualizing, editing, dry-running, governing, and publishing `agentskills.io` (`SKILL.md` + `.zip`) workflows across local directories, GitHub repositories, Google Cloud Agent Registry, and Gemini Enterprise Skills Store.

## 1. Launch Interactive Studio

1. Run `python3 app/app.py serve --skills-dir examples --port 8080` to start the local studio with write access enabled.
2. Open `http://localhost:8080` to explore DAG flows, edit graphs in Studio, inspect inter-skill dependencies, compile Mermaid diagrams, and run prompt routing simulations.

## 2. Audit Compliance & Skill Sprawl (CI/CD Gates)

1. Run `python3 app/app.py check --skills-dir <dir>` to verify `agentskills.io` compliance and strict Kahn DAG acyclicity.
2. Run `python3 app/app.py sprawl --skills-dir <dir> --fail-below 80 --strict` to enforce routing overlap, drift, ownership, and tool-binding governance in CI/CD pipelines.

## 3. Export Zero-CDN Static Portal

1. Run `python3 app/app.py export --skills-dir <dir> --out portal.html` to generate a self-contained HTML portal safe for strict CSP / air-gapped environments.
