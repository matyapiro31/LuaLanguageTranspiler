# luac — Lua → MSIL transpiler

A from-scratch compiler that translates **Lua** (a near-complete Lua 5.2, plus a
few 5.3 bits) into **CIL/MSIL** and assembles it to a runnable .NET program with
`ilasm`. The goal is to run Lua code with **no interpreter at run time**, so
compiled programs work in AOT / interpreter-less environments.

```
Lua source ─▶ lexer ─▶ parser (AST) ─▶ codegen (.il text) ─▶ ilasm ─▶ .exe
                                            │
                        references shared luart.dll (runtime) + luabridge.dll
```

## Requirements

- **Python 3**
- the **.NET SDK** (provides `dotnet`)
- **ilasm** (the IL assembler). Install as a global tool with
  `dotnet tool install -g Microsoft.NETCore.ILAsm`, which puts it under
  `~/.dotnet/tools`.

The build discovers both tools automatically: it looks at the environment
variables `LUAC_ILASM` / `LUAC_DOTNET`, then `PATH`, then well-known install
directories (`~/.dotnet/tools`, `%LOCALAPPDATA%\dotnet-tools`, the platform
dotnet locations incl. `/usr/local/share/dotnet` on macOS). If a tool lives
somewhere unusual, point the matching env var at it:

```sh
export LUAC_ILASM=/path/to/ilasm
```

Works on Windows, macOS and Linux, and from any shell (sh/bash/zsh/PowerShell).

**Lua-CSharp needs no manual setup.** The interpreter layer (used by debug
builds and the test suite for `load`/`dofile`) depends on
[Lua-CSharp][Lua-CSharp], referenced as a NuGet package
(`LuaCSharp` in `bridge.interp/bridge.interp.csproj`). The first `dotnet build`
of the bridge — run automatically by the driver and by `regress.sh` — restores
it from nuget.org and caches it; no submodule, clone, or DLL placement is
required (just network access on that first build). To pin a different version,
edit the `<PackageReference>` version there.

## Usage

```sh
# compile to build/<name>.exe (+ .il + .runtimeconfig.json)
python luac.py tests/t01_basics.lua -o build

# compile and run
python luac.py tests/t01_basics.lua -o build --run

# just print the generated IL
python luac.py tests/t01_basics.lua --il-only

# interpreter-less release build (no Lua.dll dependency; see below)
python luac.py tests/t01_basics.lua -o build --release

# compile a require-able module, or a whole directory as a project
python luac.py mymod.lua -o build --module --name mymod
python luac.py src/ -o build --project --main main.lua

# run a produced exe directly
dotnet build/t01_basics.exe
```

### Test / regression scripts (all portable)

```sh
./regress.sh          # gating checks: C# tests + require + release separation, then the Lua suite
python regress.py     # same thing, invoked directly
./build.sh            # compile + run every tests/*.lua
```

`regress.ps1` / `build.ps1` are PowerShell wrappers for the same Python scripts.

## Architecture

The runtime is **not** re-emitted into every program. It lives in shared
assemblies deployed next to each compiled exe:

- **`luart.dll`** — the Lua runtime (`Lua.RT`, `Lua.Table`, `Lua.Closure`,
  `Lua.Cell`, …), assembled once from `luac/runtime_il.py`.
- **`luabridge.dll`** — pure C# helpers with **no interpreter dependency**:
  `string.format`, the Lua pattern matcher, coroutines, file/OS I/O, `package`,
  number parsing, etc. This is what makes release builds interpreter-free.
- **`luabridge.interp.dll` + `Lua.dll`** — the optional interpreter layer
  (references [Lua-CSharp]). Deployed only in **debug** builds; it implements
  `load`/`dofile`/`loadfile` and the debug-mode introspection. A **release**
  build (`--release`) omits it entirely.

So `load`, `dofile`, `loadfile`, `string.dump`→`load` round-trips and the deeper
`debug` functions require a debug build; everything else (patterns, formatting,
coroutines, all of io/os/table/math/string/utf8/bit32/package-of-compiled-dlls)
runs in pure C# and works in a release/AOT build.

## Language & library support

**Language** — full expression/statement grammar: all operators, `if/while/
repeat/for` (numeric + generic), `break`, `goto`/labels, closures with upvalue
capture, multiple return values, varargs, method syntax, metatables (all
metamethods), **proper tail calls** (via the CLR `tail.` prefix), and Lua-style
descriptive runtime errors (`attempt to call a nil value (global 'x')`, etc.).

**Standard library** (Lua 5.2, essentially complete):
`math`, `string` (incl. pattern matching and `string.format` with `%q`/`%a`),
`table`, `io` (files, `popen`, `tmpfile`), `os` (`date`/`time`/`execute`/…),
`coroutine`, `bit32`, `package`/`require`, `utf8` (5.3), and the base functions
(`pcall`/`error`/`select`/`pairs`/`load`/…).

**Not modelled**: integer/float subtype distinction (all numbers are IEEE
doubles, i.e. 5.2 semantics), and the parts of `debug`/`gc` that require a live
interpreter call stack or deterministic GC.

## Testing

The stock [Lua-CSharp] test suite lives under `tests/`. As of the latest work,
all *in-scope* tests pass; the few that don't are excluded by design (they test
the reference interpreter's own scanner/GC, or spawn the `lua` CLI). The
`tests/*_generic.lua` files re-run interpreter-`load`-based test logic through
the transpiler directly, so our own codegen/error paths are covered too.

## Design notes

- **Dynamic typing**: every Lua value is a .NET `object` (`nil`=null,
  bool/number(double) boxed, string, `Lua.Table`, `Lua.Closure`, userdata).
- **Closures**: every Lua local lives in a `Lua.Cell` (a mutable box). An inner
  function captures the *cell*, so shared mutation works with no escape
  analysis. A function compiles to `object[] funcN(object[] upvals, object[] args)`;
  a closure is `{ Func fn; object[] ups }`.
- **Calls & multiple values**: arguments and results are `object[]`; the last
  expression in an argument/return/assignment list expands if it is a call or `...`.
- **Coroutines** are thread-based (one thread + a semaphore pair per coroutine),
  so yields inside metamethods work naturally.

## Files

| path | role |
|------|------|
| `luac/lexer.py`      | tokenizer |
| `luac/ast.py`        | AST node definitions |
| `luac/parser.py`     | recursive-descent parser |
| `luac/codegen.py`    | AST → CIL emitter |
| `luac/runtime_il.py` | hand-written IL runtime → `luart.dll` |
| `luac/driver.py`     | glue: parse → emit → `ilasm` → exe; portable tool discovery |
| `luac.py`            | CLI entry point |
| `bridge/`            | pure C# `luabridge.dll` (no interpreter) |
| `bridge.interp/`     | optional interpreter layer (`load`, debug); references Lua-CSharp |
| `bridge.tests/`      | xUnit tests for the C# bridge |
| `tests/*.lua`        | Lua test suite (+ `*_generic.lua` transpiler-direct variants) |
| `regress.py`, `build_all.py` | portable test runners (`*.sh` / `*.ps1` wrappers) |

[Lua-CSharp]: https://github.com/nuskey8/Lua-CSharp
