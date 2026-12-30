# ci-commons

Reusable, SHA-pinned GitHub Actions CI/CD pipelines you can manage and roll out to **any repository from one single browser tab**.

## One-Click Control Center (Single Browser)

No need to open every repo individually:

1. **One-time secret setup:** Create a [fine-grained PAT](https://github.com/settings/tokens?type=beta) scoped to your repos with **Contents (Read & write)**, **Pull requests (Read & write)**, **Workflows (Read & write)** (plus **Administration (Read & write)** if you want automatic branch protection). Save it once as repository secret **`CI_ROLLOUT_TOKEN`** in [Actions Secrets](https://github.com/kage-art/ci-commons/settings/secrets/actions/new).
2. **One-click Actions rollout:** Open [Actions → Rollout CI/CD to Repos → Run workflow](https://github.com/kage-art/ci-commons/actions/workflows/rollout.yml) and pick:
   - `manifest` (sync every enabled entry in `repos.json`)
   - `single` (one specific `owner/repo`)
   - `all-missing` (every non-archived repo you own without workflows)
   - `all` (every non-archived repo you own)
   Leave `dry_run` checked first to preview the summary table, then uncheck to open PRs (or push directly).
3. **Config-as-code auto-sync:** Edit [`repos.json`](repos.json) in the GitHub web editor, flip `"enabled": true` on any repo, and commit to `main` — `rollout.yml` automatically rolls out your changes across every enabled repo.
4. **Control Center page:** Enable GitHub Pages on `docs/` (or open [`docs/index.html`](docs/index.html)) for one-click links and an interactive snippet/config generator.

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
| `rollout.yml` | One-click browser dispatcher + `repos.json` auto-sync across repos | `target_mode`, `target_repo`, `profile`, `include_security`, `include_release`, `include_dependabot`, `apply_branch_protection`, `delivery_mode`, `ref`, `dry_run` |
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
python scripts/rollout.py --validate-manifest-only
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
