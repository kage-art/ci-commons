#!/usr/bin/env python3
"""Audit GitHub Actions workflows for production security hardening.

Checks every YAML file under .github/workflows/:
1. Top-level `permissions` is declared (empty dict `{}` preferred).
2. Every job declares `timeout-minutes`.
3. Every external `uses:` action reference is pinned to a 40-char commit SHA
   (local `./` paths and reusable workflow refs to `kage-art/ci-commons` are allowed).
4. Every `actions/checkout` step explicitly sets `persist-credentials: false`.
5. No direct `${{ inputs.* }}` or `${{ github.event.* }}` interpolation inside `run:` blocks.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

import yaml

SHA_PIN_RE = re.compile(r"^[0-9a-f]{40}$")
UNSAFE_RUN_EXPR_RE = re.compile(
    r"\$\{\{\s*(inputs\.|github\.event\.(pull_request|issue|comment|head_commit)\.|github\.head_ref)"
)
LOCAL_OR_SELF_RE = re.compile(r"^(\./|kage-art/ci-commons/\.github/workflows/)")


def _load_yaml(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path}: expected top-level YAML mapping")
    return data


def audit_workflow(path: Path, content: dict[str, Any] | None = None) -> list[str]:
    """Return a list of hardening violations for a single workflow file."""
    errors: list[str] = []
    data = content if content is not None else _load_yaml(path)

    # Note: PyYAML parses `on:` as boolean True unless quoted.
    if "permissions" not in data:
        errors.append(f"{path}: missing top-level `permissions` block")

    jobs = data.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        errors.append(f"{path}: missing or empty `jobs` mapping")
        return errors

    for job_id, job in jobs.items():
        if not isinstance(job, dict):
            errors.append(f"{path}: job `{job_id}` must be a mapping")
            continue

        # Job-level reusable workflow call (`uses:` instead of `steps:`).
        if "uses" in job:
            uses_ref = str(job["uses"])
            _check_uses_pin(path, f"job `{job_id}`", uses_ref, errors)
            continue

        if "timeout-minutes" not in job:
            errors.append(f"{path}: job `{job_id}` missing `timeout-minutes`")

        steps = job.get("steps")
        if not isinstance(steps, list):
            errors.append(f"{path}: job `{job_id}` missing `steps` list")
            continue

        for idx, step in enumerate(steps, start=1):
            if not isinstance(step, dict):
                continue
            step_label = step.get("name") or f"step #{idx}"

            if "uses" in step:
                uses_ref = str(step["uses"])
                _check_uses_pin(path, f"job `{job_id}` / {step_label}", uses_ref, errors)
                if uses_ref.startswith("actions/checkout@"):
                    step_with = step.get("with") or {}
                    if not isinstance(step_with, dict) or step_with.get("persist-credentials") is not False:
                        errors.append(
                            f"{path}: job `{job_id}` / {step_label}: "
                            "actions/checkout must set `persist-credentials: false`"
                        )

            if "run" in step:
                run_body = str(step["run"])
                match = UNSAFE_RUN_EXPR_RE.search(run_body)
                if match:
                    errors.append(
                        f"{path}: job `{job_id}` / {step_label}: "
                        f"unsafe expression `{match.group(0)}}}` directly inside `run:` — pass via `env:`"
                    )

    return errors


def _check_uses_pin(path: Path, location: str, uses_ref: str, errors: list[str]) -> None:
    if uses_ref.startswith("docker://"):
        return
    if LOCAL_OR_SELF_RE.match(uses_ref):
        return
    if "@" not in uses_ref:
        errors.append(f"{path}: {location}: action `{uses_ref}` is missing a ref/SHA")
        return
    _, ref = uses_ref.rsplit("@", 1)
    if not SHA_PIN_RE.match(ref):
        errors.append(
            f"{path}: {location}: action `{uses_ref}` must be pinned to a 40-char commit SHA"
        )


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    target_dir = Path(args[0]) if args else Path(".github/workflows")

    if not target_dir.is_dir():
        print(f"ERROR: directory not found: {target_dir}", file=sys.stderr)
        return 2

    files = sorted([*target_dir.glob("*.yml"), *target_dir.glob("*.yaml")])
    if not files:
        print(f"ERROR: no workflow YAML files found in {target_dir}", file=sys.stderr)
        return 2

    all_errors: list[str] = []
    for wf_path in files:
        try:
            all_errors.extend(audit_workflow(wf_path))
        except Exception as exc:
            all_errors.append(f"{wf_path}: failed to parse YAML: {exc}")

    if all_errors:
        print("Hardening audit FAILED:", file=sys.stderr)
        for err in all_errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"Hardening audit PASSED ({len(files)} workflow files verified).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
