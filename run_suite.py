#!/usr/bin/env python
"""Run every tests/*.lua through luac, categorize the outcome."""
import os
import shutil
import subprocess
import sys

from luac.driver import ILASM, DOTNET, HEADER, RUNTIMECONFIG, compile_to_il, copy_bridge

ROOT = os.path.dirname(os.path.abspath(__file__))
TESTS = os.path.join(ROOT, "tests")
OUT = os.path.join(ROOT, "build", "suite")
# Start from a clean output dir: stale artifacts here (e.g. a symlink loop that
# crept in) can intermittently break the .NET host's assembly probing.
shutil.rmtree(OUT, ignore_errors=True)
os.makedirs(OUT, exist_ok=True)
copy_bridge(OUT)

SKIP = {"t01_basics.lua", "t02_functions.lua", "t03_stdlib.lua"}


def first_line(s, n=1):
    lines = [l for l in s.splitlines() if l.strip()]
    return " / ".join(lines[:n])[:200]


def run_one(path):
    base = os.path.splitext(os.path.basename(path))[0]
    src = open(path, encoding="utf-8", errors="replace").read()
    # 1) parse + codegen
    try:
        il = compile_to_il(src, asm_name=base, filename=path)
    except Exception as e:
        return ("PARSE/CODEGEN", f"{type(e).__name__}: {e}".splitlines()[0][:200])
    il_path = os.path.join(OUT, base + ".il")
    open(il_path, "w", encoding="utf-8").write(il)
    # 2) ilasm
    exe = os.path.join(OUT, base + ".exe")
    r = subprocess.run([ILASM, il_path, "/exe", "/output:" + exe],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(exe):
        errs = [l for l in r.stdout.splitlines() if "error" in l.lower()]
        return ("ILASM", first_line("\n".join(errs) or r.stdout))
    open(os.path.join(OUT, base + ".runtimeconfig.json"), "w").write(RUNTIMECONFIG)
    # 3) run
    try:
        r = subprocess.run([DOTNET, exe], capture_output=True, text=True,
                           timeout=30, cwd=TESTS)
    except subprocess.TimeoutExpired:
        return ("TIMEOUT", "")
    if r.returncode != 0:
        return ("RUNTIME", first_line(r.stderr or r.stdout))
    return ("OK", first_line(r.stdout, 1))


def main():
    files = sorted(f for f in os.listdir(TESTS)
                   if f.endswith(".lua") and f not in SKIP)
    results = []
    for f in files:
        cat, msg = run_one(os.path.join(TESTS, f))
        results.append((f, cat, msg))
        print(f"{cat:14} {f:16} {msg}")
    print("\n=== summary ===")
    from collections import Counter
    c = Counter(r[1] for r in results)
    for k in ("OK", "RUNTIME", "ILASM", "PARSE/CODEGEN", "TIMEOUT"):
        if c.get(k):
            print(f"  {k:14} {c[k]}")
    print(f"  total          {len(results)}")


if __name__ == "__main__":
    main()
