#!/usr/bin/env python3
"""Full regression, portable (Windows/macOS/Linux; any shell).

Gating checks: C# bridge unit tests + require() module test + release/debug
separation. The Lua test suite runs non-gating (summary only).
"""
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)

from luac.driver import DOTNET  # portable tool discovery lives in the driver

fail = 0


def section(title):
    print("=" * 20 + " " + title + " " + "=" * 20)


def run(cmd, **kw):
    return subprocess.run(cmd, text=True, encoding="utf-8", errors="replace", **kw)


section("C# bridge unit tests")
r = run([DOTNET, "test", os.path.join("bridge.tests", "bridge.tests.csproj"),
         "--nologo", "-v", "q"])
if r.returncode != 0:
    fail = 1

print()
section("require() module test")
r = run([sys.executable, "test_require.py"], capture_output=True)
for line in (r.stdout or "").splitlines():
    if re.search(r"built module|REQUIRE OK|require regression", line):
        print(line)
if r.returncode != 0:
    print(r.stderr or "", file=sys.stderr)
    fail = 1

print()
section("release/debug separation")
r = run([sys.executable, "test_release.py"], capture_output=True)
for line in (r.stdout or "").splitlines():
    if re.search(r"release dlls|release separation", line):
        print(line)
if r.returncode != 0:
    print(r.stderr or "", file=sys.stderr)
    fail = 1

print()
section("Lua test suite")
r = run([sys.executable, "run_suite.py"], capture_output=True)
lines = ((r.stdout or "") + (r.stderr or "")).splitlines()
for line in lines[-7:]:
    print(line)

print()
if fail == 0:
    print("REGRESSION: gating checks (C# tests + require) passed")
else:
    print("REGRESSION: FAILURES above")
sys.exit(fail)
