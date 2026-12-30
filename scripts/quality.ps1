param(
    [Parameter(Position = 0)]
    [ValidateSet("backend", "frontend", "security", "tests", "build", "advanced-static", "hardcoding", "all", "fix")]
    [string]$Profile = "all"
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Push-Location $RepoRoot
try {
    python scripts/quality.py $Profile
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
