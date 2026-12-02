---
id: RUN-0002
title: "Cloud Run (IAP + Firestore HA) & Air-Gapped Bundle Deployment"
status: accepted
owner: julienmiquel@google.com
area: [deployment, cloud-run, airgap, storage]
related_files: [Dockerfile, .dockerignore, app/app.py, app/enterprise_integrations.py]
updated: 2026-12-02
summary: "Step-by-step instructions to deploy Agent Skill Studio on Cloud Run with IAP & Cloud Firestore HA, or package a verified offline air-gapped release bundle."
---

# Runbook: Cloud Run & Air-Gapped Deployment

## 1. Google Cloud Run (Multi-Replica HA with Firestore + IAP)
```bash
gcloud run deploy agent-skill-studio \
  --source . \
  --region europe-west9 \
  --set-env-vars "GCP_PROJECT=<YOUR_PROJECT_ID>,GCP_LOCATION=global,READ_ONLY=true,SKILL_STUDIO_STORAGE=firestore,FIRESTORE_DATABASE=(default)"
```
- Front the service with **Identity-Aware Proxy (IAP)** so `X-Goog-Authenticated-User-Email` automatically drives RBAC (`viewer` / `author` / `approver` / `admin`) and 4-eyes approval enforcement.
- Grant the Cloud Run runtime service account `roles/datastore.user` (for Firestore), plus `roles/agentregistry.viewer` / publisher IAM roles when using live Agent Registry connectors.
- Verify `/health` reports `"storage_backend": {"backend": "firestore", "ha_multi_replica": true}`.

## 2. Offline / Air-Gapped Release Bundle
```bash
python3 app/app.py airgap \
  --skills-dir examples \
  --out-dir dist/airgap-bundle \
  --sign-secret "$SKILL_STUDIO_SIGNING_SECRET"
```
- Produces `index.html` (Zero-CDN + `connect-src 'none'` strict CSP), signed `bundles/*.zip` + `.sha256` + `.attestation.json`, `reports/security-report.sarif`, `reports/sprawl-report.md`, `reports/eval-report.json`, `reports/promptfooconfig.yaml`, `run-airgap.sh`, and SHA-256 `airgap-manifest.json`.
- Serve offline on an isolated workstation via `./dist/airgap-bundle/run-airgap.sh 8080`.
