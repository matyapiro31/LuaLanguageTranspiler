# Thin wrapper: all logic lives in build_all.py (portable).
param([switch]$NoRun)
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = if (Get-Command python3 -ErrorAction SilentlyContinue) { "python3" } else { "python" }
$extra = @(); if ($NoRun) { $extra += "--no-run" }
& $py (Join-Path $dir "build_all.py") @extra
exit $LASTEXITCODE
