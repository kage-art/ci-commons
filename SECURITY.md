# Security Policy

## Reporting a Vulnerability

If you discover a security issue in any reusable workflow, script, or template in `ci-commons`, please **do not** open a public issue.

Use GitHub Security Advisories (**Security → Advisories → Report a vulnerability**) on this repository so we can coordinate a fix before public disclosure.

## Hardening Standards

All reusable workflows in this repository follow these baseline guarantees:

- **Immutable action pinning:** Every external GitHub Action is pinned to a full 40-character commit SHA.
- **Least-privilege tokens:** Top-level `permissions: {}`; jobs request only the specific scopes they require.
- **No leaked credentials:** `actions/checkout` always sets `persist-credentials: false` unless explicitly required.
- **Injection resistance:** Dynamic inputs and branch/PR metadata are passed via `env:` rather than direct shell interpolation inside `run:` blocks.
- **Bounded execution:** Every job defines an explicit `timeout-minutes`.
- **Automated updates:** Dependabot opens weekly PRs for `github-actions` SHA updates.

## Recommended Pinning for Consumers

For maximum supply-chain security, pin callers to a specific commit SHA or immutable release tag instead of `@main`:

```yaml
uses: kage-art/ci-commons/.github/workflows/auto-ci.yml@v1.0.0 # or full commit SHA
```
