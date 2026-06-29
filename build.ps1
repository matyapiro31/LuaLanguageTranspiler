# Compile and run every test under tests/ ; report pass/fail.
param([switch]$Run = $true)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root

$tests = Get-ChildItem "$root/tests/*.lua" | Sort-Object Name
$fail = 0
foreach ($t in $tests) {
    Write-Host "==== $($t.Name) ====" -ForegroundColor Cyan
    if ($Run) {
        python luac.py $t.FullName -o build --run
    } else {
        python luac.py $t.FullName -o build
    }
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAILED: $($t.Name)" -ForegroundColor Red
        $fail++
    }
}
if ($fail -eq 0) {
    Write-Host "`nAll $($tests.Count) tests passed." -ForegroundColor Green
} else {
    Write-Host "`n$fail test(s) failed." -ForegroundColor Red
    exit 1
}
