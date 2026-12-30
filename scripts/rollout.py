#!/usr/bin/env python3
"""Centralized GitHub Actions rollout tool for kage-art/ci-commons.

Applies reusable CI/CD workflow templates from one place (GitHub Actions UI,
repos.json manifest, or local CLI) across one or many GitHub repositories.
Uses Python stdlib only so it runs anywhere with zero extra installs.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

API_BASE = "https://api.github.com"
SELF_REPO_SUFFIX = "/ci-commons"
ROLLOUT_BRANCH = "ci/sync-ci-commons"

PROFILE_TEMPLATE_MAP: dict[str, tuple[str, str]] = {
    "auto": ("caller-auto-ci.yml", ".github/workflows/ci.yml"),
    "node": ("caller-node.yml", ".github/workflows/ci.yml"),
    "python": ("caller-python.yml", ".github/workflows/ci.yml"),
    "pages": ("caller-pages.yml", ".github/workflows/pages.yml"),
    "docker": ("caller-docker.yml", ".github/workflows/docker.yml"),
    "release": ("caller-release.yml", ".github/workflows/release.yml"),
}


@dataclass(frozen=True)
class RepoTarget:
    name: str
    profile: str = "auto"
    ref: str = "main"
    mode: str = "pr"
    security: bool = True
    release: bool = False
    dependabot: bool = True
    branch_protection: bool = False


@dataclass(frozen=True)
class FileChange:
    path: str
    status: str  # "create", "update", "unchanged"


@dataclass(frozen=True)
class RolloutResult:
    repo: str
    profile: str
    mode: str
    action: str  # "skipped", "dry-run", "pr-opened", "pr-updated", "pushed", "error"
    changes: list[FileChange]
    detail: str = ""


class GitHubClient:
    """Minimal GitHub REST API wrapper."""

    def __init__(
        self,
        token: str,
        api_base: str = API_BASE,
        transport: Callable[[urllib.request.Request], tuple[int, str]] | None = None,
    ) -> None:
        self.token = token
        self.api_base = api_base.rstrip("/")
        self._transport = transport

    def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        allow_404: bool = False,
    ) -> Any:
        url = path if path.startswith("http") else f"{self.api_base}/{path.lstrip('/')}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {self.token}",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "ci-commons-rollout",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"

        req = urllib.request.Request(url, data=data, headers=headers, method=method)

        if self._transport is not None:
            status, text = self._transport(req)
        else:
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    status = resp.status
                    text = resp.read().decode("utf-8")
            except urllib.error.HTTPError as err:
                status = err.code
                text = err.read().decode("utf-8", errors="replace")

        if status == 404 and allow_404:
            return None
        if status >= 400:
            raise RuntimeError(f"GitHub API {method} {path} failed ({status}): {text[:400]}")
        return json.loads(text) if text.strip() else None


def render_files(target: RepoTarget, templates_dir: Path) -> dict[str, str]:
    """Return mapping of destination repo path -> rendered file content."""
    if target.profile not in PROFILE_TEMPLATE_MAP:
        raise ValueError(f"Unsupported profile `{target.profile}` for {target.name}")

    entries: list[tuple[str, str]] = [PROFILE_TEMPLATE_MAP[target.profile]]
    if target.security:
        entries.append(("caller-security.yml", ".github/workflows/security.yml"))
    if target.release and target.profile != "release":
        entries.append(("caller-release.yml", ".github/workflows/release.yml"))
    if target.dependabot:
        entries.append(("dependabot.yml", ".github/dependabot.yml"))

    rendered: dict[str, str] = {}
    for template_name, dest_path in entries:
        src = templates_dir / template_name
        if not src.is_file():
            raise FileNotFoundError(f"Template missing: {src}")
        text = src.read_text(encoding="utf-8")
        rendered[dest_path] = text.replace("@main", f"@{target.ref}")
    return rendered


def load_manifest(manifest_path: Path) -> tuple[str, list[RepoTarget]]:
    """Load enabled targets from repos.json."""
    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("repos.json must be a JSON object")

    owner = str(raw.get("owner") or "").strip()
    if not owner:
        raise ValueError("repos.json must define `owner`")

    defaults = raw.get("defaults") or {}
    if not isinstance(defaults, dict):
        raise ValueError("repos.json `defaults` must be an object")

    targets: list[RepoTarget] = []
    for item in raw.get("repos") or []:
        if not isinstance(item, dict):
            raise ValueError("Each entry in repos.json `repos` must be an object")
        name = str(item.get("name") or "").strip()
        if not name or "/" not in name:
            raise ValueError(f"Invalid repository name in manifest: {name!r}")
        if not item.get("enabled", False):
            continue
        if name.lower().endswith(SELF_REPO_SUFFIX):
            continue
        targets.append(
            RepoTarget(
                name=name,
                profile=str(item.get("profile", defaults.get("profile", "auto"))),
                ref=str(item.get("ref", defaults.get("ref", "main"))),
                mode=str(item.get("mode", defaults.get("mode", "pr"))),
                security=bool(item.get("security", defaults.get("security", True))),
                release=bool(item.get("release", defaults.get("release", False))),
                dependabot=bool(item.get("dependabot", defaults.get("dependabot", True))),
                branch_protection=bool(
                    item.get("branch_protection", defaults.get("branch_protection", False))
                ),
            )
        )
    return owner, targets


def validate_manifest(manifest_path: Path) -> list[str]:
    """Return list of validation errors for repos.json (empty list means valid)."""
    errors: list[str] = []
    try:
        raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"Invalid JSON: {exc}"]

    if not isinstance(raw, dict):
        return ["Top-level value must be a JSON object"]
    if not raw.get("owner"):
        errors.append("Missing required `owner` string")
    repos = raw.get("repos")
    if not isinstance(repos, list):
        errors.append("`repos` must be a JSON array")
        return errors

    seen: set[str] = set()
    for idx, entry in enumerate(repos):
        if not isinstance(entry, dict):
            errors.append(f"repos[{idx}] must be an object")
            continue
        name = entry.get("name")
        if not isinstance(name, str) or "/" not in name:
            errors.append(f"repos[{idx}].name must be in `owner/repo` format")
        elif name in seen:
            errors.append(f"Duplicate repository entry: {name}")
        else:
            seen.add(name)
        profile = entry.get("profile", "auto")
        if profile not in PROFILE_TEMPLATE_MAP:
            errors.append(f"repos[{idx}].profile `{profile}` not in {sorted(PROFILE_TEMPLATE_MAP)}")
        mode = entry.get("mode", "pr")
        if mode not in ("pr", "direct"):
            errors.append(f"repos[{idx}].mode `{mode}` must be `pr` or `direct`")
    return errors


def discover_repos(
    client: GitHubClient,
    owner: str,
    target_mode: str,
    default_profile: str,
    ref: str,
    delivery_mode: str,
    security: bool,
    release: bool,
    dependabot: bool,
    branch_protection: bool,
) -> list[RepoTarget]:
    """Discover owner repositories matching `all` or `all-missing`."""
    repos: list[dict[str, Any]] = []
    page = 1
    while True:
        batch = client.request(
            "GET",
            f"user/repos?affiliation=owner&per_page=100&page={page}",
        )
        if not isinstance(batch, list) or not batch:
            break
        repos.extend(batch)
        if len(batch) < 100:
            break
        page += 1

    targets: list[RepoTarget] = []
    for repo in repos:
        full_name = str(repo.get("full_name") or "")
        if not full_name.lower().startswith(f"{owner.lower()}/"):
            continue
        if repo.get("archived") or repo.get("fork"):
            continue
        if full_name.lower().endswith(SELF_REPO_SUFFIX):
            continue
        if target_mode == "all-missing":
            wf = client.request(
                "GET",
                f"repos/{full_name}/contents/.github/workflows",
                allow_404=True,
            )
            if wf:
                continue
        targets.append(
            RepoTarget(
                name=full_name,
                profile=default_profile,
                ref=ref,
                mode=delivery_mode,
                security=security,
                release=release,
                dependabot=dependabot,
                branch_protection=branch_protection,
            )
        )
    return targets


def _get_remote_file(
    client: GitHubClient, repo: str, path: str, ref: str
) -> tuple[str | None, str | None]:
    encoded_path = urllib.parse.quote(path, safe="/")
    data = client.request(
        "GET",
        f"repos/{repo}/contents/{encoded_path}?ref={urllib.parse.quote(ref, safe='')}",
        allow_404=True,
    )
    if not isinstance(data, dict) or data.get("type") != "file":
        return None, None
    raw_b64 = str(data.get("content") or "").replace("\n", "")
    decoded = base64.b64decode(raw_b64).decode("utf-8", errors="replace")
    return str(data.get("sha")), decoded


def _ensure_branch(
    client: GitHubClient, repo: str, base_branch: str, target_branch: str
) -> None:
    existing = client.request(
        "GET",
        f"repos/{repo}/git/ref/heads/{urllib.parse.quote(target_branch, safe='/')}",
        allow_404=True,
    )
    if existing:
        return
    base_ref = client.request(
        "GET",
        f"repos/{repo}/git/ref/heads/{urllib.parse.quote(base_branch, safe='/')}",
    )
    base_sha = base_ref["object"]["sha"]
    client.request(
        "POST",
        f"repos/{repo}/git/refs",
        {"ref": f"refs/heads/{target_branch}", "sha": base_sha},
    )


def _apply_branch_protection(client: GitHubClient, repo: str, branch: str) -> None:
    client.request(
        "PUT",
        f"repos/{repo}/branches/{urllib.parse.quote(branch, safe='/')}/protection",
        {
            "required_status_checks": None,
            "enforce_admins": False,
            "required_pull_request_reviews": {
                "dismiss_stale_reviews": True,
                "require_code_owner_reviews": False,
                "required_approving_review_count": 0,
            },
            "restrictions": None,
            "required_conversation_resolution": True,
            "allow_force_pushes": False,
            "allow_deletions": False,
            "block_creations": False,
        },
    )


def rollout_repo(
    client: GitHubClient,
    target: RepoTarget,
    templates_dir: Path,
    dry_run: bool = True,
) -> RolloutResult:
    """Apply rendered workflow templates to a single target repository."""
    if target.mode not in ("pr", "direct"):
        raise ValueError(f"Unsupported delivery mode: {target.mode}")

    repo_info = client.request("GET", f"repos/{target.name}")
    default_branch = str(repo_info["default_branch"])
    desired = render_files(target, templates_dir)

    compare_ref = default_branch
    changes: list[FileChange] = []
    pending_writes: list[tuple[str, str, str | None]] = []

    for dest_path, desired_content in desired.items():
        remote_sha, remote_content = _get_remote_file(client, target.name, dest_path, compare_ref)
        if remote_content is not None and remote_content.replace("\r\n", "\n") == desired_content.replace("\r\n", "\n"):
            changes.append(FileChange(path=dest_path, status="unchanged"))
        else:
            status = "create" if remote_sha is None else "update"
            changes.append(FileChange(path=dest_path, status=status))
            pending_writes.append((dest_path, desired_content, remote_sha))

    if not pending_writes and not target.branch_protection:
        return RolloutResult(
            repo=target.name,
            profile=target.profile,
            mode=target.mode,
            action="skipped",
            changes=changes,
            detail="Already up to date",
        )

    if dry_run:
        return RolloutResult(
            repo=target.name,
            profile=target.profile,
            mode=target.mode,
            action="dry-run",
            changes=changes,
            detail=f"{len(pending_writes)} file(s) would change"
            + (" + branch protection" if target.branch_protection else ""),
        )

    action = "skipped"
    detail = "Already up to date"

    if pending_writes:
        write_branch = ROLLOUT_BRANCH if target.mode == "pr" else default_branch
        if target.mode == "pr":
            _ensure_branch(client, target.name, default_branch, write_branch)

        for dest_path, content, _ in pending_writes:
            # Fetch latest SHA on the write branch so re-runs update cleanly.
            branch_sha, branch_content = _get_remote_file(client, target.name, dest_path, write_branch)
            if branch_content is not None and branch_content.replace("\r\n", "\n") == content.replace("\r\n", "\n"):
                continue
            body: dict[str, Any] = {
                "message": f"ci: sync {dest_path} from ci-commons",
                "content": base64.b64encode(content.encode("utf-8")).decode("ascii"),
                "branch": write_branch,
            }
            if branch_sha:
                body["sha"] = branch_sha
            encoded_path = urllib.parse.quote(dest_path, safe="/")
            client.request("PUT", f"repos/{target.name}/contents/{encoded_path}", body)

        if target.mode == "pr":
            owner = target.name.split("/", 1)[0]
            open_prs = client.request(
                "GET",
                f"repos/{target.name}/pulls?state=open&head={urllib.parse.quote(f'{owner}:{write_branch}', safe='')}",
            )
            if isinstance(open_prs, list) and open_prs:
                action = "pr-updated"
                detail = str(open_prs[0].get("html_url") or "")
            else:
                pr = client.request(
                    "POST",
                    f"repos/{target.name}/pulls",
                    {
                        "title": "ci: adopt reusable pipelines from ci-commons",
                        "head": write_branch,
                        "base": default_branch,
                        "body": (
                            "Automated rollout from `kage-art/ci-commons`.\n\n"
                            f"- Profile: `{target.profile}`\n"
                            f"- Ref: `{target.ref}`\n"
                            f"- Security: `{target.security}`\n"
                            f"- Release: `{target.release}`\n"
                            f"- Dependabot: `{target.dependabot}`\n"
                        ),
                    },
                )
                action = "pr-opened"
                detail = str(pr.get("html_url") or "")
        else:
            action = "pushed"
            detail = f"Updated on `{default_branch}`"

    if target.branch_protection:
        _apply_branch_protection(client, target.name, default_branch)
        detail = f"{detail}; branch protection enabled" if detail else "Branch protection enabled"

    return RolloutResult(
        repo=target.name,
        profile=target.profile,
        mode=target.mode,
        action=action,
        changes=changes,
        detail=detail,
    )


def format_summary_markdown(results: list[RolloutResult], dry_run: bool) -> str:
    """Format rollout results as a concise GitHub Step Summary table."""
    mode_label = "DRY RUN (no changes written)" if dry_run else "LIVE ROLLOUT"
    lines = [f"## ci-commons Rollout — {mode_label}", ""]
    if not results:
        lines.append("No target repositories matched.")
        return "\n".join(lines) + "\n"

    lines.append("| Repository | Profile | Mode | Result | Files | Detail |")
    lines.append("| --- | --- | --- | --- | --- | --- |")
    for r in results:
        files = ", ".join(f"`{c.path}` ({c.status})" for c in r.changes) or "—"
        lines.append(
            f"| `{r.repo}` | `{r.profile}` | `{r.mode}` | **{r.action}** | {files} | {r.detail} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Roll out ci-commons workflows to GitHub repos")
    parser.add_argument("--manifest", type=Path, default=Path("repos.json"))
    parser.add_argument("--templates", type=Path, default=Path("templates"))
    parser.add_argument(
        "--target-mode",
        choices=["manifest", "single", "all-missing", "all"],
        default="manifest",
    )
    parser.add_argument("--repo", default="")
    parser.add_argument("--owner", default="kage-art")
    parser.add_argument("--profile", choices=sorted(PROFILE_TEMPLATE_MAP), default="auto")
    parser.add_argument("--ref", default="main")
    parser.add_argument("--mode", choices=["pr", "direct"], default="pr")
    parser.add_argument("--security", action="store_true", default=False)
    parser.add_argument("--release", action="store_true", default=False)
    parser.add_argument("--dependabot", action="store_true", default=False)
    parser.add_argument("--branch-protection", action="store_true", default=False)
    parser.add_argument("--apply", action="store_true", help="Write changes (default is dry-run)")
    parser.add_argument("--validate-manifest-only", action="store_true")
    args = parser.parse_args(argv)

    if args.validate_manifest_only:
        errs = validate_manifest(args.manifest)
        if errs:
            for err in errs:
                print(f"ERROR: {err}", file=sys.stderr)
            return 1
        print(f"Manifest valid: {args.manifest}")
        return 0

    token = os.environ.get("CI_ROLLOUT_TOKEN") or os.environ.get("GH_TOKEN") or ""
    if not token:
        print(
            "ERROR: Missing CI_ROLLOUT_TOKEN secret. Create a fine-grained PAT with "
            "Contents (read/write), Pull requests (read/write), Workflows (read/write), "
            "and optionally Administration (read/write for branch protection), then save it "
            "as repository secret CI_ROLLOUT_TOKEN.",
            file=sys.stderr,
        )
        return 1

    client = GitHubClient(token=token)
    dry_run = not args.apply

    if args.target_mode == "manifest":
        _, targets = load_manifest(args.manifest)
    elif args.target_mode == "single":
        if not args.repo or "/" not in args.repo:
            print("ERROR: --repo owner/name is required when --target-mode=single", file=sys.stderr)
            return 1
        targets = [
            RepoTarget(
                name=args.repo.strip(),
                profile=args.profile,
                ref=args.ref,
                mode=args.mode,
                security=args.security,
                release=args.release,
                dependabot=args.dependabot,
                branch_protection=args.branch_protection,
            )
        ]
    else:
        targets = discover_repos(
            client=client,
            owner=args.owner,
            target_mode=args.target_mode,
            default_profile=args.profile,
            ref=args.ref,
            delivery_mode=args.mode,
            security=args.security,
            release=args.release,
            dependabot=args.dependabot,
            branch_protection=args.branch_protection,
        )

    results: list[RolloutResult] = []
    failed = False
    for target in targets:
        try:
            results.append(rollout_repo(client, target, args.templates, dry_run=dry_run))
        except Exception as exc:
            failed = True
            results.append(
                RolloutResult(
                    repo=target.name,
                    profile=target.profile,
                    mode=target.mode,
                    action="error",
                    changes=[],
                    detail=str(exc),
                )
            )

    summary = format_summary_markdown(results, dry_run=dry_run)
    print(summary)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as fh:
            fh.write(summary)

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
