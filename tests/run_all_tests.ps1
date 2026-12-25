# ============================================================
# CycleIQ — Master Test Runner
# Run from ml-service root:
#   cd "...\ml-service"
#   .\tests\run_all_tests.ps1
#
# Requirements:
#   pip install pytest pytest-asyncio
#   (httpx NOT required — we call handlers directly)
# ============================================================

param(
    [switch]$Verbose,
    [switch]$FailFast,
    [string]$Category = "all"   # A|B|C|D|E|F|G|H|I|all
)

$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "════════════════════════════════════════" -ForegroundColor Cyan
Write-Host " CYCLEIQ — 500+ Test Suite Runner" -ForegroundColor Cyan
Write-Host "════════════════════════════════════════" -ForegroundColor Cyan
Write-Host ""

# Ensure we are in ml-service root
if (-not (Test-Path "app\main.py")) {
    Write-Error "Run this script from the ml-service root directory."
    exit 1
}

# Build pytest args
$args = @("tests", "--tb=short", "-q")
if ($Verbose) { $args = @("tests", "-v", "--tb=long") }
if ($FailFast) { $args += "-x" }

# Category filter
if ($Category -ne "all") {
    $args += "-k"
    $args += $Category
}

# Always generate a JUnit XML report
$reportDir = "tests\reports"
New-Item -ItemType Directory -Path $reportDir -Force | Out-Null
$xmlReport = "$reportDir\results.xml"
$args += "--junit-xml=$xmlReport"

Write-Host "Running: pytest $($args -join ' ')" -ForegroundColor Yellow
Write-Host ""

# Run pytest
$exitCode = 0
try {
    & python -m pytest @args
    $exitCode = $LASTEXITCODE
} catch {
    Write-Error "pytest failed: $_"
    $exitCode = 1
}

Write-Host ""
if ($exitCode -eq 0) {
    Write-Host "✅ All tests passed." -ForegroundColor Green
} else {
    Write-Host "❌ Some tests failed. See output above." -ForegroundColor Red
}

Write-Host "Report: $xmlReport" -ForegroundColor Cyan
exit $exitCode
