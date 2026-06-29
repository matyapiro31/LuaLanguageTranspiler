#!/usr/bin/env bash
# Full regression: C# bridge unit tests + require() module test + Lua test suite.
set -u
cd "$(dirname "$0")"
fail=0

echo "==================== C# bridge unit tests ===================="
dotnet test bridge.tests/bridge.tests.csproj --nologo -v q || fail=1

echo
echo "==================== require() module test ===================="
python test_require.py | grep -aE "built module|REQUIRE OK|require regression"
[ "${PIPESTATUS[0]}" -eq 0 ] || fail=1

echo
echo "==================== release/debug separation ===================="
python test_release.py | grep -aE "release dlls|release separation"
[ "${PIPESTATUS[0]}" -eq 0 ] || fail=1

echo
echo "==================== Lua test suite ===================="
python run_suite.py 2>&1 | tail -7

echo
if [ "$fail" -eq 0 ]; then
  echo "REGRESSION: gating checks (C# tests + require) passed"
else
  echo "REGRESSION: FAILURES above"
fi
exit $fail
