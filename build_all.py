#!/usr/bin/env python3
"""Compile (and optionally run) every test under tests/; report pass/fail.
Portable replacement for the old PowerShell-only build.ps1."""
import argparse
import glob
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
os.chdir(ROOT)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-run", action="store_true", help="compile only")
    args = ap.parse_args()

    tests = sorted(glob.glob(os.path.join(ROOT, "tests", "*.lua")))
    fail = 0
    for t in tests:
        print(f"==== {os.path.basename(t)} ====")
        cmd = [sys.executable, "luac.py", t, "-o", "build"]
        if not args.no_run:
            cmd.append("--run")
        r = subprocess.run(cmd)
        if r.returncode != 0:
            print(f"FAILED: {os.path.basename(t)}")
            fail += 1
    if fail == 0:
        print(f"\nAll {len(tests)} tests passed.")
    else:
        print(f"\n{fail} test(s) failed.")
        sys.exit(1)


if __name__ == "__main__":
    main()
