# Post-Codegen Security & Quality Remediation Checklist

Consult this reference when `scripts/audit_and_fix.py` or CodeMender reports a `CRITICAL` or `HIGH` defect.

## 1. Syntax & Runtime Safety
- **Python**: Verify `ast.parse` + `compile(..., "exec")`; eliminate bare `except:`; close SQLite/file handles via context managers (`with`).
- **JavaScript / TypeScript**: Run `node --check` on generated scripts; sanitize dynamic HTML sinks (`textContent` or escaping helper).

## 2. High-Impact Vulnerability Classes (OWASP / CWE)
- **CWE-22 (Path Traversal)**: Resolve paths via `pathlib.Path.resolve()` and enforce `target.is_relative_to(allowed_root)`; reject `..`, leading `/`, and reserved directory names (`dist`, `.git`).
- **CWE-918 (SSRF)**: Validate `https://` scheme, reject private/loopback/link-local/metadata IPs, disable blind redirects (`allow_redirects=False` or re-validate every hop), and pin DNS resolution against rebinding.
- **CWE-78 / CWE-94 (Injection / Dynamic Exec)**: Never use `shell=True`, `os.system`, `eval`, `exec`, `pickle.loads`, or unparameterized SQL strings.
- **CWE-347 (Signature Verification Bypass)**: When a verification key/secret is supplied, fail closed if the signature block is stripped or missing; compare digests with `hmac.compare_digest`.
- **Authentication / Header Spoofing**: Only trust proxy-injected identity headers (e.g., `X-Goog-Authenticated-User-Email`) when running behind verified proxy/IAP enforcement or explicit JWT assertion validation.
- **CWE-798 (Hardcoded Secrets)**: Move all API keys, tokens, and private keys to environment variables or Secret Manager.

## 3. Bounded Fix Loop Policy
1. Patch the root cause (never weaken tests or suppress warnings blindly).
2. Add or update a regression unit test covering the fixed edge case.
3. Re-run `python3 scripts/audit_and_fix.py --changed --run-tests`.
4. Stop after **2 cycles** and report any residual risk explicitly to the user.
