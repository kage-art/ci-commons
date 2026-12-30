#!/usr/bin/env bash
set -euo pipefail

# Wire any local Git repository into kage-art/ci-commons reusable workflows.
# Usage:
#   ./scripts/bootstrap-ci.sh /path/to/repo [auto|node|python|pages|docker|release] [--security] [--release] [--dependabot] [--ref main] [--force]

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <target-repo> [auto|node|python|pages|docker|release] [--security] [--release] [--dependabot] [--ref <ref>] [--force]" >&2
  exit 1
fi

TARGET_REPO="$1"
shift

PROFILE="auto"
if [[ $# -gt 0 && ! "$1" =~ ^-- ]]; then
  PROFILE="$1"
  shift
fi

INCLUDE_SECURITY=false
INCLUDE_RELEASE=false
INCLUDE_DEPENDABOT=false
FORCE=false
REF="main"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --security) INCLUDE_SECURITY=true; shift ;;
    --release) INCLUDE_RELEASE=true; shift ;;
    --dependabot) INCLUDE_DEPENDABOT=true; shift ;;
    --force) FORCE=true; shift ;;
    --ref) REF="$2"; shift 2 ;;
    *) echo "Unknown option: $1" >&2; exit 1 ;;
  esac
done

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TEMPLATES_DIR="$(cd "$SCRIPT_DIR/../templates" && pwd)"
DEST_GITHUB="$TARGET_REPO/.github"
DEST_WORKFLOWS="$DEST_GITHUB/workflows"

mkdir -p "$DEST_WORKFLOWS"

copy_template() {
  local src="$TEMPLATES_DIR/$1"
  local dest="$2"
  if [[ ! -f "$src" ]]; then
    echo "ERROR: template not found: $src" >&2
    exit 1
  fi
  if [[ -f "$dest" && "$FORCE" != "true" ]]; then
    echo "WARN: skipping existing file (pass --force to overwrite): $dest" >&2
    return 0
  fi
  sed "s/@main/@${REF}/g" "$src" > "$dest"
  echo "Wrote $dest"
}

case "$PROFILE" in
  auto)    copy_template "caller-auto-ci.yml" "$DEST_WORKFLOWS/ci.yml" ;;
  node)    copy_template "caller-node.yml"    "$DEST_WORKFLOWS/ci.yml" ;;
  python)  copy_template "caller-python.yml"  "$DEST_WORKFLOWS/ci.yml" ;;
  pages)   copy_template "caller-pages.yml"   "$DEST_WORKFLOWS/pages.yml" ;;
  docker)  copy_template "caller-docker.yml"  "$DEST_WORKFLOWS/docker.yml" ;;
  release) copy_template "caller-release.yml" "$DEST_WORKFLOWS/release.yml" ;;
  *) echo "ERROR: unsupported profile: $PROFILE" >&2; exit 1 ;;
esac

if [[ "$INCLUDE_SECURITY" == "true" ]]; then
  copy_template "caller-security.yml" "$DEST_WORKFLOWS/security.yml"
fi

if [[ "$INCLUDE_RELEASE" == "true" && "$PROFILE" != "release" ]]; then
  copy_template "caller-release.yml" "$DEST_WORKFLOWS/release.yml"
fi

if [[ "$INCLUDE_DEPENDABOT" == "true" ]]; then
  copy_template "dependabot.yml" "$DEST_GITHUB/dependabot.yml"
fi

echo "Done! Review files under $DEST_GITHUB, commit on a branch, and open a PR."
