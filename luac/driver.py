"""Driver: compile a Lua source file to IL and (optionally) a .exe via ilasm.

The Lua runtime lives in a shared `luart.dll` (assembled once from runtime_il.py).
Each compiled program/module is its own assembly that references `[luart]` for the
runtime types and `[luabridge]` for the C# bridge (load/patterns/coroutines/format).
"""

import os
import re
import shutil
import subprocess
import sys

from .parser import parse
from .codegen import Compiler, FuncGen
from .runtime_il import RUNTIME_IL


def _find_tool(env_var, names, extra_dirs):
    """Locate a CLI tool portably: env var > PATH > well-known directories.
    Falls back to the bare command name so subprocess resolves via PATH at
    run time (and fails with a clear FileNotFoundError if truly absent)."""
    p = os.environ.get(env_var)
    if p and os.path.isfile(p):
        return p
    for n in names:
        w = shutil.which(n)
        if w:
            return w
    for d in extra_dirs:
        if not d:
            continue
        for n in names:
            c = os.path.join(d, n)
            if os.path.isfile(c):
                return c
    return names[-1]


_HOME = os.path.expanduser("~")
ILASM = _find_tool(
    "LUAC_ILASM",
    ["ilasm.exe", "ilasm"] if os.name == "nt" else ["ilasm"],
    [
        os.path.join(_HOME, ".dotnet", "tools"),   # dotnet global tools (all OSes)
        os.path.join(os.environ.get("LOCALAPPDATA", ""), "dotnet-tools"),
    ],
)
DOTNET = _find_tool(
    "LUAC_DOTNET",
    ["dotnet.exe", "dotnet"] if os.name == "nt" else ["dotnet"],
    [
        os.environ.get("DOTNET_ROOT", ""),
        r"C:\Program Files\dotnet" if os.name == "nt" else None,
        "/usr/local/share/dotnet",   # macOS default install
        "/usr/share/dotnet",         # linux distro packages
        "/usr/lib/dotnet",
        os.path.join(_HOME, ".dotnet"),
    ],
)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUNTIME_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runtime_il.py")
LUART_DIR = os.path.join(ROOT, "build", "runtime")
LUART_DLL = os.path.join(LUART_DIR, "luart.dll")

# program-assembly header: an exe (entrypoint) or a module dll
HEADER = """.assembly extern System.Runtime {{ .ver 9:0:0:0 }}
.assembly extern System.Console {{ .ver 9:0:0:0 }}
.assembly extern System.Collections {{ .ver 9:0:0:0 }}
.assembly extern luart {{ }}
.assembly extern luabridge {{ }}
.assembly '{name}' {{ }}
.module '{name}.{ext}'
"""

# luart.dll header (the runtime itself)
LUART_HEADER = """.assembly extern System.Runtime { .ver 9:0:0:0 }
.assembly extern System.Console { .ver 9:0:0:0 }
.assembly extern System.Collections { .ver 9:0:0:0 }
.assembly extern luabridge { }
.assembly luart { }
.module luart.dll
"""

BRIDGE_DIR = os.path.join(ROOT, "bridge")
INTERP_DIR = os.path.join(ROOT, "bridge.interp")
# building bridge.interp also builds the pure bridge (project reference); its
# output dir holds luabridge.dll (pure) + luabridge.interp.dll + Lua-CSharp dlls.
BRIDGE_OUT = os.path.join(INTERP_DIR, "bin", "Release", "net9.0")
CORE_DLLS = ("luabridge.dll",)                                   # always (pure, no interpreter)
INTERP_DLLS = ("luabridge.interp.dll", "Lua.dll", "Lua.Annotations.dll")  # debug only

RUNTIMECONFIG = """{
  "runtimeOptions": {
    "tfm": "net9.0",
    "framework": { "name": "Microsoft.NETCore.App", "version": "9.0.0" }
  }
}
"""

MAIN_WRAPPER = r"""
.class public abstract auto ansi sealed beforefieldinit Lua.Program
       extends [System.Runtime]System.Object
{{
{main}
}}
"""

# runtime type names that move to luart.dll (Lua.Program stays in the program asm)
_RT_TYPES = re.compile(r"\bLua\.(RT|Table|Closure|Cell|Func|LuaError|Cmp)\b")


def _qualify_luart(il_body):
    """Prefix runtime type references with [luart], leaving string literals alone."""
    out = []
    for line in il_body.splitlines():
        if line.lstrip().startswith("ldstr "):
            out.append(line)
        else:
            out.append(_RT_TYPES.sub(r"[luart]Lua.\1", line))
    return "\n".join(out)


def compile_to_il(src, asm_name="program", filename="<input>", module=False):
    chunk = parse(src, filename)
    comp = Compiler()
    main = FuncGen(comp, parent=None, is_main=True, name="Main")
    # implicit, reassignable _ENV bound to the global table (Lua _ENV semantics)
    main.emit("ldsfld class Lua.Table Lua.RT::G")
    main.declare_local("_ENV")
    main.gen_block(chunk.body)
    methods = [main.render_main()] + comp.methods
    body = _qualify_luart("\n\n".join(_indent(m, "  ") for m in methods))
    parts = [
        HEADER.format(name=asm_name, ext="dll" if module else "exe"),
        MAIN_WRAPPER.format(main=body),
    ]
    return "\n".join(parts)


def compile_module_to_il(src, asm_name="module", filename="<input>"):
    """Compile a Lua file as a require-able module: its chunk becomes a public
    `Lua.Program::ModuleMain(upvals, args)` that returns the module's value."""
    chunk = parse(src, filename)
    comp = Compiler()
    mod = FuncGen(comp, parent=None, is_main=False, params=[], is_vararg=True, name="ModuleMain")
    mod.emit("ldsfld class Lua.Table Lua.RT::G")
    mod.declare_local("_ENV")
    mod.emit("ldarg.1")
    mod.emit("ldc.i4.0")
    mod.emit("call object[] Lua.RT::Rest(object[], int32)")
    mod.vararg_slot = mod.new_local("object[]")
    mod.emit("stloc " + str(mod.vararg_slot))
    mod.push_block(chunk.body)
    for s in chunk.body:
        mod.gen_stat(s)
    mod.pop_block()
    methods = [mod.render_function()] + comp.methods
    body = _qualify_luart("\n\n".join(_indent(m, "  ") for m in methods))
    parts = [
        HEADER.format(name=asm_name, ext="dll"),
        MAIN_WRAPPER.format(main=body),
    ]
    return "\n".join(parts)


def _indent(text, pad):
    return "\n".join(pad + line if line else line for line in text.splitlines())


def ensure_bridge():
    """Build the bridge assemblies (pure luabridge + optional interp), return dir."""
    if all(os.path.exists(os.path.join(BRIDGE_OUT, d)) for d in CORE_DLLS + INTERP_DLLS):
        return BRIDGE_OUT
    res = subprocess.run(
        [DOTNET, "build", os.path.join(INTERP_DIR, "bridge.interp.csproj"), "-c", "Release"],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        sys.stderr.write(res.stdout + "\n" + res.stderr + "\n")
        raise RuntimeError("failed to build bridge")
    return BRIDGE_OUT


def ensure_luart():
    """Assemble luart.dll from runtime_il.py if missing or out of date."""
    if os.path.exists(LUART_DLL) and \
       os.path.getmtime(LUART_DLL) >= os.path.getmtime(RUNTIME_PY):
        return LUART_DLL
    os.makedirs(LUART_DIR, exist_ok=True)
    il_path = os.path.join(LUART_DIR, "luart.il")
    with open(il_path, "w", encoding="utf-8") as f:
        f.write(LUART_HEADER + RUNTIME_IL)
    res = subprocess.run([ILASM, il_path, "-dll", "-output:" + LUART_DLL],
                         capture_output=True, text=True)
    if res.returncode != 0 or not os.path.exists(LUART_DLL):
        sys.stderr.write(res.stdout + "\n" + res.stderr + "\n")
        raise RuntimeError("failed to assemble luart.dll")
    return LUART_DLL


def copy_bridge(outdir, release=False):
    """Copy the shared runtime + bridge DLLs next to a compiled program.

    Debug deploys the interpreter (load/patterns via Lua-CSharp); release omits
    it entirely so the program has no interpreter / Lua.dll dependency.
    """
    import shutil
    ensure_luart()
    src = ensure_bridge()
    shutil.copy2(LUART_DLL, os.path.join(outdir, "luart.dll"))
    dlls = CORE_DLLS if release else CORE_DLLS + INTERP_DLLS
    for d in dlls:
        s = os.path.join(src, d)
        if os.path.exists(s):
            shutil.copy2(s, os.path.join(outdir, d))


def compile_file(path, outdir=None, run=False, release=False):
    src = open(path, "r", encoding="utf-8", errors="replace").read()
    base = os.path.splitext(os.path.basename(path))[0]
    outdir = outdir or os.path.dirname(os.path.abspath(path))
    os.makedirs(outdir, exist_ok=True)
    il_path = os.path.join(outdir, base + ".il")
    exe_path = os.path.join(outdir, base + ".exe")
    cfg_path = os.path.join(outdir, base + ".runtimeconfig.json")

    il = compile_to_il(src, asm_name=base, filename=path)
    with open(il_path, "w", encoding="utf-8") as f:
        f.write(il)

    res = subprocess.run(
        [ILASM, il_path, "-exe", "-output:" + exe_path],
        capture_output=True, text=True,
    )
    if res.returncode != 0 or not os.path.exists(exe_path):
        sys.stderr.write(res.stdout + "\n" + res.stderr + "\n")
        raise RuntimeError(f"ilasm failed for {path}")

    with open(cfg_path, "w", encoding="utf-8") as f:
        f.write(RUNTIMECONFIG)

    copy_bridge(outdir, release=release)

    if run:
        return run_exe(exe_path)
    return exe_path


def compile_module(path, outdir=None, module_name=None, release=False):
    """Compile a Lua file to a require-able <name>.dll next to the caller's exe."""
    src = open(path, "r", encoding="utf-8", errors="replace").read()
    base = module_name or os.path.splitext(os.path.basename(path))[0]
    outdir = outdir or os.path.dirname(os.path.abspath(path))
    os.makedirs(outdir, exist_ok=True)
    il_path = os.path.join(outdir, base + ".module.il")
    dll_path = os.path.join(outdir, base + ".dll")

    il = compile_module_to_il(src, asm_name=base, filename=path)
    with open(il_path, "w", encoding="utf-8") as f:
        f.write(il)
    res = subprocess.run([ILASM, il_path, "-dll", "-output:" + dll_path],
                         capture_output=True, text=True)
    if res.returncode != 0 or not os.path.exists(dll_path):
        sys.stderr.write(res.stdout + "\n" + res.stderr + "\n")
        raise RuntimeError(f"ilasm failed for module {path}")
    copy_bridge(outdir, release=release)
    return dll_path


def compile_project(srcdir, outdir, main="main.lua", release=False):
    """Compile every .lua under srcdir: `main` becomes the .exe, the rest become
    require-able module .dlls. A nested path a/b/c.lua maps to module 'a.b.c'."""
    srcdir = os.path.abspath(srcdir)
    os.makedirs(outdir, exist_ok=True)
    main_norm = main.replace("\\", "/")
    built = []
    for root, _, files in os.walk(srcdir):
        for fn in sorted(files):
            if not fn.endswith(".lua"):
                continue
            full = os.path.join(root, fn)
            rel = os.path.relpath(full, srcdir).replace("\\", "/")
            if rel == main_norm:
                continue
            modname = rel[:-4].replace("/", ".")   # strip .lua, path -> dotted
            compile_module(full, outdir=outdir, module_name=modname, release=release)
            built.append(modname)
    exe = compile_file(os.path.join(srcdir, main), outdir=outdir, release=release)
    return exe, built


def run_exe(exe_path):
    res = subprocess.run([DOTNET, exe_path], capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    return res.returncode, res.stdout, res.stderr
