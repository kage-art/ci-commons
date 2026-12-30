# Contributing to ci-commons

## Adding or Updating a Reusable Workflow

1. Create a feature branch from `main` (direct pushes are blocked by branch protection).
2. Follow all hardening rules enforced by `scripts/verify-hardening.py`:
   - Declare top-level `permissions: {}` and minimal per-job permissions.
   - Pin every external action to a full 40-character commit SHA with a `# vX.Y.Z` version comment.
   - Set `timeout-minutes` on every job.
   - Pass `persist-credentials: false` to `actions/checkout`.
   - Never interpolate `${{ inputs.* }}` or `${{ github.event.* }}` directly inside `run:` shell commands; map them through `env:`.
3. Add or update a matching caller template in `templates/`.
4. Document all `inputs`, `secrets`, and `outputs` in `README.md`.
5. Run local verification before opening a PR:
   ```bash
   python scripts/verify-hardening.py
   python -m unittest discover -s tests -v
   ```
6. Open a PR using a [Conventional Commits](https://www.conventionalcommits.org/) title (e.g., `feat: add java-ci reusable workflow`).
