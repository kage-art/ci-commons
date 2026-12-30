from __future__ import annotations

import base64
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = ROOT / "scripts" / "rollout.py"
TEMPLATES_DIR = ROOT / "templates"

spec = importlib.util.spec_from_file_location("rollout", SCRIPT_PATH)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = mod
spec.loader.exec_module(mod)


class FakeGitHub:
    """In-memory mock of the GitHub REST API used by rollout.py."""

    def __init__(self, files: dict[str, str] | None = None, default_branch: str = "main") -> None:
        self.default_branch = default_branch
        self.files: dict[tuple[str, str], str] = {}
        for path, content in (files or {}).items():
            self.files[(default_branch, path)] = content
        self.branches: dict[str, str] = {default_branch: "base-sha-123"}
        self.prs: list[dict[str, Any]] = []
        self.writes: list[tuple[str, str]] = []
        self.protection_applied = False

    def __call__(self, req: Any) -> tuple[int, str]:
        method = req.get_method()
        url = req.full_url
        body = json.loads(req.data.decode("utf-8")) if req.data else None
        path = url.split("api.github.com/", 1)[1]

        if method == "GET" and path == "repos/kage-art/demo":
            return 200, json.dumps({"full_name": "kage-art/demo", "default_branch": self.default_branch})

        if method == "GET" and "/contents/" in path:
            file_part, query = path.split("?", 1)
            rel_path = file_part.split("/contents/", 1)[1]
            ref = query.split("ref=", 1)[1]
            content = self.files.get((ref, rel_path))
            if content is None:
                return 404, '{"message": "Not Found"}'
            return 200, json.dumps({
                "type": "file",
                "sha": f"sha-{ref}-{rel_path}",
                "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
            })

        if method == "PUT" and "/contents/" in path:
            rel_path = path.split("/contents/", 1)[1]
            content = base64.b64decode(body["content"]).decode("utf-8")
            self.files[(body["branch"], rel_path)] = content
            self.writes.append((method, path))
            return 201, json.dumps({"content": {"path": rel_path}})

        if method == "GET" and "/git/ref/heads/" in path:
            branch = path.split("/git/ref/heads/", 1)[1]
            if branch not in self.branches:
                return 404, '{"message": "Not Found"}'
            return 200, json.dumps({"object": {"sha": self.branches[branch]}})

        if method == "POST" and path.endswith("/git/refs"):
            branch = body["ref"].replace("refs/heads/", "")
            self.branches[branch] = body["sha"]
            self.writes.append((method, path))
            return 201, json.dumps({"ref": body["ref"]})

        if method == "GET" and "/pulls?" in path:
            return 200, json.dumps(self.prs)

        if method == "POST" and path.endswith("/pulls"):
            pr = {"html_url": "https://github.com/kage-art/demo/pull/42", **body}
            self.prs.append(pr)
            self.writes.append((method, path))
            return 201, json.dumps(pr)

        if method == "PUT" and path.endswith("/protection"):
            self.protection_applied = True
            self.writes.append((method, path))
            return 200, json.dumps({})

        return 404, f'{{"message": "Unhandled {method} {path}"}}'


class RolloutTests(unittest.TestCase):
    def test_manifest_file_is_valid(self) -> None:
        errors = mod.validate_manifest(ROOT / "repos.json")
        self.assertEqual(errors, [])

    def test_render_files_substitutes_ref(self) -> None:
        target = mod.RepoTarget(
            name="kage-art/demo",
            profile="node",
            ref="v1.0.0",
            security=True,
            release=True,
            dependabot=True,
        )
        rendered = mod.render_files(target, TEMPLATES_DIR)
        self.assertIn(".github/workflows/ci.yml", rendered)
        self.assertIn(".github/workflows/security.yml", rendered)
        self.assertIn(".github/workflows/release.yml", rendered)
        self.assertIn(".github/dependabot.yml", rendered)
        self.assertIn("@v1.0.0", rendered[".github/workflows/ci.yml"])

    def test_dry_run_performs_no_writes(self) -> None:
        fake = FakeGitHub()
        client = mod.GitHubClient(token="test", transport=fake)
        target = mod.RepoTarget(name="kage-art/demo", profile="auto", security=True, dependabot=True)
        res = mod.rollout_repo(client, target, TEMPLATES_DIR, dry_run=True)
        self.assertEqual(res.action, "dry-run")
        self.assertEqual(fake.writes, [])

    def test_pr_rollout_creates_branch_commits_and_opens_pr(self) -> None:
        fake = FakeGitHub()
        client = mod.GitHubClient(token="test", transport=fake)
        target = mod.RepoTarget(
            name="kage-art/demo",
            profile="python",
            mode="pr",
            security=True,
            dependabot=False,
            branch_protection=True,
        )
        res = mod.rollout_repo(client, target, TEMPLATES_DIR, dry_run=False)
        self.assertEqual(res.action, "pr-opened")
        self.assertIn("pull/42", res.detail)
        self.assertTrue(fake.protection_applied)
        self.assertIn("ci/sync-ci-commons", fake.branches)

    def test_idempotent_skip_when_files_match(self) -> None:
        target = mod.RepoTarget(name="kage-art/demo", profile="auto", security=False, dependabot=False)
        rendered = mod.render_files(target, TEMPLATES_DIR)
        fake = FakeGitHub(files=rendered)
        client = mod.GitHubClient(token="test", transport=fake)
        res = mod.rollout_repo(client, target, TEMPLATES_DIR, dry_run=False)
        self.assertEqual(res.action, "skipped")
        self.assertEqual(fake.writes, [])


if __name__ == "__main__":
    unittest.main()
