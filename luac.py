#!/usr/bin/env python
"""luac: Lua -> MSIL transpiler (compiles via ilasm).

Usage:
  python luac.py <file.lua> [-o OUTDIR] [--run] [--il-only]
  python luac.py <file.lua> --module [-o OUTDIR] [--name NAME]   # -> require-able <name>.dll
"""

import argparse
import os
import sys

from luac.driver import compile_file, compile_to_il, compile_module, compile_project


def main(argv=None):
    ap = argparse.ArgumentParser(description="Lua -> MSIL transpiler")
    ap.add_argument("file", help="Lua source file")
    ap.add_argument("-o", "--outdir", default=None, help="output directory")
    ap.add_argument("--run", action="store_true", help="run after compiling")
    ap.add_argument("--il-only", action="store_true", help="emit .il, do not assemble")
    ap.add_argument("--module", action="store_true",
                    help="compile as a require-able module .dll (exposes ModuleMain)")
    ap.add_argument("--name", default=None, help="module name (defaults to file stem)")
    ap.add_argument("--release", action="store_true",
                    help="release deploy: omit the Lua interpreter (no load/patterns, no Lua.dll)")
    ap.add_argument("--project", action="store_true",
                    help="treat <file> as a source dir: build all .lua (main.lua -> exe, rest -> module dlls)")
    ap.add_argument("--main", default="main.lua", help="project entry file (with --project)")
    args = ap.parse_args(argv)

    if args.project:
        outdir = args.outdir or os.path.join(args.file, "build")
        exe, mods = compile_project(args.file, outdir, main=args.main, release=args.release)
        print(f"built {len(mods)} module(s): {', '.join(mods)}")
        print(f"compiled -> {exe}")
        return 0

    if args.module:
        dll = compile_module(args.file, outdir=args.outdir, module_name=args.name, release=args.release)
        print(f"compiled module -> {dll}")
        return 0

    if args.il_only:
        src = open(args.file, encoding="utf-8").read()
        sys.stdout.write(compile_to_il(src, filename=args.file))
        return 0

    if args.run:
        code, out, err = compile_file(args.file, outdir=args.outdir, run=True, release=args.release)
        sys.stdout.write(out)
        if err:
            sys.stderr.write(err)
        return code
    else:
        exe = compile_file(args.file, outdir=args.outdir, release=args.release)
        print(f"compiled -> {exe}")
        return 0


if __name__ == "__main__":
    sys.exit(main())
