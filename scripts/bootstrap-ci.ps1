<#
.SYNOPSIS
    Wire any local Git repository into kage-art/ci-commons reusable workflows.

.EXAMPLE
    .\scripts\bootstrap-ci.ps1 -TargetRepo "C:\path\to\my-app" -Profile auto -IncludeSecurity -IncludeDependabot
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$TargetRepo,

    [ValidateSet("auto", "node", "python", "pages", "docker", "release")]
    [string]$Profile = "auto",

    [switch]$IncludeSecurity,
    [switch]$IncludeRelease,
    [switch]$IncludeDependabot,
    [string]$Ref = "main",
    [switch]$Force
)

$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$TemplatesDir = Join-Path (Split-Path -Parent $ScriptDir) "templates"
$ResolvedTarget = Resolve-Path $TargetRepo
$DestWorkflows = Join-Path $ResolvedTarget ".github\workflows"

if (-not (Test-Path $DestWorkflows)) {
    New-Item -ItemType Directory -Path $DestWorkflows -Force | Out-Null
}

function Copy-Template {
    param(
        [string]$TemplateName,
        [string]$DestPath
    )
    $src = Join-Path $TemplatesDir $TemplateName
    if (-not (Test-Path $src)) {
        throw "Template not found: $src"
    }
    if ((Test-Path $DestPath) -and (-not $Force)) {
        Write-Warning "Skipping existing file (use -Force to overwrite): $DestPath"
        return
    }
    $content = Get-Content -Path $src -Raw -Encoding UTF8
    $content = $content -replace "@main", "@$Ref"
    Set-Content -Path $DestPath -Value $content -Encoding UTF8 -NoNewline
    Write-Host "Wrote $DestPath" -ForegroundColor Green
}

switch ($Profile) {
    "auto"    { Copy-Template "caller-auto-ci.yml" (Join-Path $DestWorkflows "ci.yml") }
    "node"    { Copy-Template "caller-node.yml"    (Join-Path $DestWorkflows "ci.yml") }
    "python"  { Copy-Template "caller-python.yml"  (Join-Path $DestWorkflows "ci.yml") }
    "pages"   { Copy-Template "caller-pages.yml"   (Join-Path $DestWorkflows "pages.yml") }
    "docker"  { Copy-Template "caller-docker.yml"  (Join-Path $DestWorkflows "docker.yml") }
    "release" { Copy-Template "caller-release.yml" (Join-Path $DestWorkflows "release.yml") }
}

if ($IncludeSecurity) {
    Copy-Template "caller-security.yml" (Join-Path $DestWorkflows "security.yml")
}

if ($IncludeRelease -and $Profile -ne "release") {
    Copy-Template "caller-release.yml" (Join-Path $DestWorkflows "release.yml")
}

if ($IncludeDependabot) {
    $DestGithub = Join-Path $ResolvedTarget ".github"
    Copy-Template "dependabot.yml" (Join-Path $DestGithub "dependabot.yml")
}

Write-Host "`nDone! Review the generated files under $ResolvedTarget\.github, then commit on a branch and open a PR." -ForegroundColor Cyan
