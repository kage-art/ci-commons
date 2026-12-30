# ci-commons

Reusable, SHA-pinned GitHub Actions CI/CD pipelines you can drop into **any repository** in under a minute.

## Quick Start (One File)

Add `.github/workflows/ci.yml` to any repository to auto-detect its stack (Node.js/TypeScript, Python, Go, Rust, or Static HTML) and run CI + security checks:

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  workflow_dispatch:

permissions: {}

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true

jobs:
  ci:
    uses: kage-art/ci-commons/.github/workflows/auto-ci.yml@main
    permissions:
      actions: read
      contents: read
      pull-requests: read
      security-events: write
    secrets: inherit
```

Or wire any local repo in one command using the bootstrap scripts:

```powershell
# PowerShell (Windows)
.\scripts\bootstrap-ci.ps1 -TargetRepo "C:\path\to\repo" -Profile auto -IncludeSecurity -IncludeDependabot
```

```bash
# Bash (macOS / Linux)
./scripts/bootstrap-ci.sh /path/to/repo auto --security --dependabot
```

Profiles: `auto`, `node`, `python`, `pages`, `docker`, `release`.

## Available Reusable Workflows

| Workflow | Purpose | Key Inputs |
| --- | --- | --- |
| `auto-ci.yml` | Auto-detects Node/TS, Python, Go, Rust, or HTML and dispatches matching CI + security | `node-version`, `python-version`, `run-security` |
| `node-ci.yml` | Node.js / TS with auto-detected `npm`, `pnpm`, `yarn`, or `bun` | `working-directory`, `node-version`, `package-manager`, `run-lint`, `run-typecheck`, `run-test`, `run-build` |
| `python-ci.yml` | Python with `ruff`, `mypy`, `pytest`, and optional package build | `working-directory`, `python-version`, `run-ruff`, `run-mypy`, `run-pytest`, `run-build`, `extra-install-args` |
| `go-ci.yml` | Go `gofmt`, `go vet`, `go test -race`, and `go build` | `working-directory`, `go-version`, `run-race` |
| `rust-ci.yml` | Rust `cargo fmt --check`, `clippy -D warnings`, `test`, and release build | `working-directory`, `toolchain`, `run-clippy` |
| `static-pages.yml` | Validate static HTML (optional build command) and deploy to GitHub Pages | `publish-dir`, `build-command`, `node-version`, `validate-html` |
| `security.yml` | Gitleaks secret scan, Dependency Review (PRs), and optional CodeQL | `enable-gitleaks`, `enable-dependency-review`, `enable-codeql`, `codeql-language` |
| `docker.yml` | Docker Buildx build, Trivy HIGH/CRITICAL scan, optional GHCR push | `context`, `dockerfile`, `image-name`, `registry`, `push`, `run-trivy-scan`, `trivy-exit-code` |
| `release.yml` | Automated GitHub Release with generated release notes on version tags | `generate-release-notes`, `prerelease`, `draft`, `files` |
| `pr-hygiene.yml` | Conventional PR title validation and tracked JSON syntax check | `require-semantic-title`, `validate-json` |

Ready-to-copy caller examples live in [`templates/`](templates/).

## Versioning & Pinning

- Use `@main` for automatic rolling updates.
- For strict supply-chain pinning, reference a release tag (e.g. `@v1.0.0`) or full 40-character commit SHA.

## Security Hardening

Every workflow in this repository enforces:

- Full 40-character SHA pinning for all third-party actions (updated weekly via Dependabot).
- Top-level `permissions: {}` with minimal per-job scopes.
- `persist-credentials: false` on every `actions/checkout` step.
- Explicit `timeout-minutes` on every job.
- Safe input handling via `env:` instead of shell interpolation in `run:` blocks.

Validate locally before committing:

```bash
python scripts/verify-hardening.py .github/workflows
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
