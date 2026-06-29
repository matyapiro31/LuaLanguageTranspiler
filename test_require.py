#!/usr/bin/env python
"""Regression test for require() of compiled Lua modules.

Compiles a set of module .dlls + a main .exe, runs the main, and checks it
reaches "REQUIRE OK". Exit 0 on success, 1 on failure.
"""
import os
import sys

from luac.driver import compile_module, compile_file

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "tests", "require")
OUT = os.path.join(ROOT, "build", "require")

# (source file, module name) — module name is what require() asks for
MODULES = [
    ("util.lua", "util"),
    ("numbermod.lua", "numbermod"),
    ("sub.lua", "sub"),
    ("app_util.lua", "app.util"),
    ("sharedmod.lua", "sharedmod"),
]


def main():
    os.makedirs(OUT, exist_ok=True)
    for fname, modname in MODULES:
        compile_module(os.path.join(SRC, fname), outdir=OUT, module_name=modname)
        print(f"  built module {modname}.dll")

    code, out, err = compile_file(os.path.join(SRC, "main.lua"), outdir=OUT, run=True)
    sys.stdout.write(out)
    if err:
        sys.stderr.write(err)

    ok = code == 0 and "REQUIRE OK" in out
    print("\nrequire regression:", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
