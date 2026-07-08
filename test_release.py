#!/usr/bin/env python
"""Verify the debug/release interpreter separation.

Release build excludes the interpreter (load -> off, no Lua.dll deployed) but
keeps all pure features. Debug build has load working.
"""
import os, sys
from luac.driver import compile_file

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "tests", "release", "check.lua")


def run(release, outdir):
    code, out, err = compile_file(SRC, outdir=outdir, run=True, release=release)
    sys.stdout.write(out)
    if err:
        sys.stderr.write(err)
    return code, out, outdir


def main():
    ok = True

    code, out, od = run(True, os.path.join(ROOT, "build", "rel_check"))
    rel_dlls = sorted(f for f in os.listdir(od) if f.endswith(".dll"))
    no_interp = "Lua.dll" not in rel_dlls and "luabridge.interp.dll" not in rel_dlls
    if not ("LOAD:off" in out and "PLAIN:hel:5-3.14" in out and "PAT:a#b#c#:key" in out
            and code == 0 and no_interp):
        ok = False
    print("  release dlls:", rel_dlls)

    code, out, od = run(False, os.path.join(ROOT, "build", "dbg_check"))
    if not ("LOAD:on:3" in out and code == 0):
        ok = False

    print("\nrelease separation:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
