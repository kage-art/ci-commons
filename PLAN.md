# ci-commons — Architecture & Design Plan

Reusable, production-hardened GitHub Actions CI/CD pipelines designed so any repository (under `kage-art` or externally) can adopt battle-tested checks, security scanning, container builds, Pages deploys, and automated releases with a few lines of YAML.

## Assumptions & Decisions

- **Visibility:** Public repository (`kage-art/ci-commons`) so both public and private repositories can invoke its reusable workflows and GitHub branch protection rules are available at zero cost.
- **Security Hardening:**
  - Every third-party action is pinned to an immutable full 40-character commit SHA with a trailing `# vX.Y.Z` comment for Dependabot updates.
  - Default workflow-level `permissions: {}` (least privilege); each job declares only the exact permissions it needs.
  - Explicit `timeout-minutes` on every job to prevent runaway runner consumption.
  - `concurrency` groups with `cancel-in-progress: true` on non-deployment/non-release workflows.
  - `persist-credentials: false` on every `actions/checkout` call unless a job explicitly pushes.
  - All caller inputs interpolated through `env:` variables in `run:` blocks to prevent script-injection vulnerabilities.
- **Versioning:** Workflows are referenced by `@main` for rolling updates (or `@v1` / pinned commit SHA for strict reproducibility). Releases follow semantic versioning.
- **Branch Protection:** `main` requires passing status checks from `self-ci.yml` (`Validate Workflows`, `Test Bootstrap Scripts`), linear/clean PR review flow, and blocks force pushes and deletions.

## Repository Layout

```text
ci-commons/
├── .github/
│   ├── CODEOWNERS
│   ├── dependabot.yml
│   └── workflows/
│       ├── self-ci.yml            # Validates workflows (actionlint, yamllint, SHA pinning) & scripts
│       ├── auto-ci.yml            # Reusable: auto-detects Node/TS, Python, Go, Rust, Static HTML
│       ├── node-ci.yml            # Reusable: Node.js / TypeScript (npm, pnpm, yarn, bun)
│       ├── python-ci.yml          # Reusable: Python (ruff, mypy, pytest, build)
│       ├── go-ci.yml              # Reusable: Go (vet, test, build)
│       ├── rust-ci.yml            # Reusable: Rust (fmt, clippy, test, build)
│       ├── static-pages.yml       # Reusable: Static site / optional build + GitHub Pages deploy
│       ├── security.yml           # Reusable: Gitleaks, Dependency Review, optional CodeQL
│       ├── docker.yml             # Reusable: Buildx build, Trivy scan, optional GHCR push
│       ├── release.yml            # Reusable: Automated GitHub Release with generated notes
│       └── pr-hygiene.yml         # Reusable: Semantic PR title + YAML/JSON validation
├── templates/                     # Copy-paste caller workflows for downstream repos
│   ├── caller-auto-ci.yml
│   ├── caller-node.yml
│   ├── caller-python.yml
│   ├── caller-pages.yml
│   ├── caller-security.yml
│   ├── caller-docker.yml
│   ├── caller-release.yml
│   └── dependabot.yml
├── scripts/
│   ├── bootstrap-ci.ps1           # PowerShell CLI to wire any repo to ci-commons
│   ├── bootstrap-ci.sh            # POSIX Bash CLI to wire any repo to ci-commons
│   └── verify-hardening.py        # Audits workflows for SHA pinning, permissions, timeouts, checkout safety
├── tests/
│   └── test_verify_hardening.py   # Unit tests for the hardening auditor
├── PLAN.md
├── README.md
├── SECURITY.md
├── CONTRIBUTING.md
└── LICENSE
```

## Verification Strategy

1. Run `scripts/verify-hardening.py` locally against all `.github/workflows/*.yml` and `templates/*.yml`.
2. Run `pytest` / `unittest` on `tests/test_verify_hardening.py`.
3. Validate PowerShell and Bash bootstrap scripts (`pwsh`/PS syntax check + `bash -n` if available).
4. Push `feat/reusable-pipelines`, open a Pull Request against `main`, and verify GitHub Actions `self-ci.yml` passes cleanly (including `actionlint` and `yamllint`).
5. Apply branch protection rules on `main` using exact check names reported by GitHub Actions.
