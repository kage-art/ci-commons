from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = ROOT / "scripts" / "verify-hardening.py"

spec = importlib.util.spec_from_file_location("verify_hardening", SCRIPT_PATH)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


VALID_SHA = "a" * 40


def _minimal_valid_workflow() -> dict[str, Any]:
    return {
        "name": "Example",
        "on": {"push": {"branches": ["main"]}},
        "permissions": {},
        "jobs": {
            "build": {
                "runs-on": "ubuntu-latest",
                "timeout-minutes": 10,
                "permissions": {"contents": "read"},
                "steps": [
                    {
                        "name": "Checkout",
                        "uses": f"actions/checkout@{VALID_SHA}",
                        "with": {"persist-credentials": False},
                    },
                    {
                        "name": "Echo safe env",
                        "env": {"TARGET": "${{ inputs.target }}"},
                        "run": 'echo "$TARGET"',
                    },
                ],
            }
        },
    }


class VerifyHardeningTests(unittest.TestCase):
    def test_valid_workflow_passes(self) -> None:
        errors = mod.audit_workflow(Path("good.yml"), _minimal_valid_workflow())
        self.assertEqual(errors, [])

    def test_missing_permissions_fails(self) -> None:
        wf = _minimal_valid_workflow()
        del wf["permissions"]
        errors = mod.audit_workflow(Path("bad.yml"), wf)
        self.assertTrue(any("permissions" in e for e in errors))

    def test_missing_timeout_fails(self) -> None:
        wf = _minimal_valid_workflow()
        del wf["jobs"]["build"]["timeout-minutes"]
        errors = mod.audit_workflow(Path("bad.yml"), wf)
        self.assertTrue(any("timeout-minutes" in e for e in errors))

    def test_unpinned_action_tag_fails(self) -> None:
        wf = _minimal_valid_workflow()
        wf["jobs"]["build"]["steps"][0]["uses"] = "actions/checkout@v4"
        errors = mod.audit_workflow(Path("bad.yml"), wf)
        self.assertTrue(any("40-char commit SHA" in e for e in errors))

    def test_checkout_without_persist_credentials_false_fails(self) -> None:
        wf = _minimal_valid_workflow()
        wf["jobs"]["build"]["steps"][0]["with"] = {}
        errors = mod.audit_workflow(Path("bad.yml"), wf)
        self.assertTrue(any("persist-credentials: false" in e for e in errors))

    def test_direct_input_interpolation_in_run_fails(self) -> None:
        wf = _minimal_valid_workflow()
        wf["jobs"]["build"]["steps"][1]["run"] = "echo ${{ inputs.target }}"
        errors = mod.audit_workflow(Path("bad.yml"), wf)
        self.assertTrue(any("unsafe expression" in e for e in errors))

    def test_all_repo_workflows_parse_and_pass(self) -> None:
        wf_dir = ROOT / ".github" / "workflows"
        files = sorted([*wf_dir.glob("*.yml"), *wf_dir.glob("*.yaml")])
        if not files:
            self.skipTest("No workflow files generated yet")
        for wf_file in files:
            data = yaml.safe_load(wf_file.read_text(encoding="utf-8"))
            errors = mod.audit_workflow(wf_file, data)
            self.assertEqual(errors, [], f"Violations in {wf_file}: {errors}")


if __name__ == "__main__":
    unittest.main()
