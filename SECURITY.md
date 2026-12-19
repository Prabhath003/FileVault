# Security Policy

## Supported versions

| Version | Supported |
| ------- | --------- |
| 1.x     | ✅ security fixes |
| < 1.0   | ❌ |

## Reporting a vulnerability

**Please do not open a public issue.** Report privately through GitHub:
<https://github.com/Prabhath003/FileVault/security/advisories/new>

Include the affected version, a description of the impact, and steps or a proof of concept to reproduce.

What to expect:

- Acknowledgement within **3 business days**.
- An initial assessment within **7 days**, and status updates at least every 14 days until resolved.
- If accepted, we develop a fix privately, publish a patched release and a GitHub security advisory
  (with credit if you want it). If declined, we explain why.
- Please allow a reasonable disclosure window (we aim for 90 days at most) before going public.

## Scope

In scope: authentication/authorisation flaws, cryptographic weaknesses, path traversal, injection,
information disclosure, share-link bypasses. Out of scope: denial of service by resource exhaustion
on unprotected deployments, findings that require already having the master keys, and social engineering.

See [docs/security.md](docs/security.md) for the threat model and hardening checklist.
