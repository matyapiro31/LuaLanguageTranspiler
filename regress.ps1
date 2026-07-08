# Thin wrapper: all logic lives in regress.py (portable).
$dir = Split-Path -Parent $MyInvocation.MyCommand.Path
$py = if (Get-Command python3 -ErrorAction SilentlyContinue) { "python3" } else { "python" }
& $py (Join-Path $dir "regress.py") @args
exit $LASTEXITCODE
