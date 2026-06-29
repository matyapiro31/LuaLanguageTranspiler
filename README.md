# luac — Lua → MSIL transpiler

A from-scratch compiler that translates a substantial subset of **Lua** into
**CIL/MSIL** and assembles it to a runnable .NET executable with `ilasm`.

```
Lua source ──▶ lexer ──▶ parser (AST) ──▶ codegen (.il text) ──▶ ilasm ──▶ .exe
                                              │
                                   self-contained Lua runtime
                                   (emitted into the same module)
```

The emitted `.il` contains both the compiled program **and** a small Lua runtime
(`Lua.RT`, `Lua.Table`, `Lua.Closure`, `Lua.Cell`, …), so the resulting `.exe`
needs no external support DLL — only the shared .NET runtime.

## Usage

```powershell
# compile to build/<name>.exe (+ .il + .runtimeconfig.json)
python luac.py tests/t01_basics.lua -o build

# compile and run
python luac.py tests/t01_basics.lua -o build --run

# just print the generated IL
python luac.py tests/t01_basics.lua --il-only

# run a produced exe directly
dotnet build/t01_basics.exe
```

Requirements: Python 3, the .NET 9 runtime (`dotnet`), and `ilasm.exe`
(here under `C:\Users\Akira\AppData\Local\dotnet-tools`). On Windows, invoke the
build from **PowerShell** — Git Bash mangles the `ilasm /exe` switch into a path.

## Language support

**Implemented**
- Values: `nil`, booleans, numbers (IEEE double), strings, tables, functions.
- All operators: `+ - * / // % ^`, `..`, `== ~= < <= > >=`, `and or not`, `#`, unary `-`.
- Control flow: `if/elseif/else`, `while`, `repeat/until`, numeric `for`,
  generic `for` (`pairs`/`ipairs`), `break`, `goto`/labels.
- Functions: locals, recursion, **closures with upvalue capture**, multiple
  return values, varargs (`...`), method syntax (`obj:m()`, `function t:m()`).
- Tables: constructors (positional/named/computed keys, trailing multi-expand),
  indexing get/set.
- Builtins: `print`, `type`, `tostring`, `tonumber`, `pairs`, `ipairs`,
  `error`, `assert`.
- Stdlib: `math` (floor, ceil, abs, sqrt, sin, cos, max, min, pi, huge),
  `string` (len, sub, upper, lower, rep, byte, char, format),
  `table` (insert, remove, concat), `io` (write).

**Not yet implemented**: metatables, coroutines, integer/float subtype
distinction (all numbers are doubles), full `string.format` width/precision,
pattern matching (`string.find/match/gsub`), the `os` library.

## Design notes

- **Dynamic typing**: every Lua value is a .NET `object`. Runtime helpers in
  `Lua.RT` implement arithmetic, comparison, truthiness, indexing and calls.
- **Closures**: every Lua local lives in a `Lua.Cell` (a mutable box). An inner
  function captures the *cell*, so shared mutation "just works" with no escape
  analysis. A function compiles to `object[] funcN(object[] upvals, object[] args)`;
  a closure is `{ Func fn; object[] ups }`.
- **Calls & multiple values**: arguments and results are `object[]`. The last
  expression in an argument/return/assignment list expands if it is a call or
  `...`.

## Files

| file | role |
|------|------|
| `luac/lexer.py`      | tokenizer |
| `luac/ast.py`        | AST node definitions |
| `luac/parser.py`     | recursive-descent parser |
| `luac/codegen.py`    | AST → CIL emitter |
| `luac/runtime_il.py` | hand-written IL runtime (emitted into every program) |
| `luac/driver.py`     | glue: parse → emit → `ilasm` → exe |
| `luac.py`            | CLI entry point |
| `tests/*.lua`        | example programs / regression tests |
