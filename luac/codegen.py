"""Code generator: Lua AST -> CIL (.il text).

Architecture
------------
* Every Lua value is a .NET `object`.
* Every Lua local variable lives in a `Lua.Cell` (a boxed mutable slot). This
  makes closure capture trivial: an inner function captures the *cell*, so
  reads/writes are shared with the enclosing scope. No escape analysis needed.
* Each Lua function becomes a static method
      object[] funcN(object[] upvals, object[] args)
  The top-level chunk becomes `void Main()`.
* Closures are `Lua.Closure { Func fn; object[] ups }`. When a function value is
  created, the enclosing function fills `ups` with the cells named in the
  child's upvalue list.
"""

import struct

from . import ast
from .parser import Paren

CORE = "[System.Runtime]"
D = CORE + "System.Double"
B = CORE + "System.Boolean"
OBJ = CORE + "System.Object"
CELL = "Lua.Cell"


class CodegenError(Exception):
    pass


def il_double(v):
    f = float(v)
    if f != f or f in (float("inf"), float("-inf")):
        raw = struct.pack("<d", f)
        return "ldc.r8 (" + " ".join(f"{b:02X}" for b in raw) + ")"
    return f"ldc.r8 {repr(f)}"


def il_string(s):
    # A quoted ldstr is fine for plain ASCII, but an embedded NUL truncates the
    # literal (the octal \000 escape terminates it), so route those — and any
    # non-ASCII — through an unambiguous UTF-16LE bytearray.
    if "\x00" not in s and all(ord(c) < 128 for c in s):
        out = []
        for c in s:
            if c == "\\":
                out.append("\\\\")
            elif c == '"':
                out.append('\\"')
            elif c == "\n":
                out.append("\\n")
            elif c == "\r":
                out.append("\\r")
            elif c == "\t":
                out.append("\\t")
            elif 32 <= ord(c) < 127:
                out.append(c)
            else:
                out.append("\\%03o" % ord(c))
        return 'ldstr "' + "".join(out) + '"'
    raw = s.encode("utf-16-le")
    return "ldstr bytearray (" + " ".join(f"{b:02X}" for b in raw) + ")"


MULTI_NODES = (ast.Call, ast.MethodCall, ast.Vararg)


class Compiler:
    """Owns the set of generated methods."""

    def __init__(self):
        self.methods = []     # rendered IL method text
        self.counter = 0

    def new_func_name(self):
        self.counter += 1
        return f"func{self.counter}"


class FuncGen:
    def __init__(self, compiler, parent=None, is_main=False,
                 params=None, is_vararg=False, name="Main"):
        self.compiler = compiler
        self.parent = parent
        self.is_main = is_main
        self.name = name
        self.params = params or []
        self.is_vararg = is_vararg

        self.lines = []
        self.locals = []          # IL local types
        self.label_n = 0
        self.blocks = [{}]        # name -> cell slot
        self.upvals = []          # ordered upvalue names
        self.upval_set = {}       # name -> index
        self.break_labels = []
        self.vararg_slot = None   # IL local holding object[] of extra args
        self.label_scopes = []    # stack of {lua_label_name -> il_label}

    # ---- emit helpers ----
    def emit(self, line):
        self.lines.append("    " + line)

    def label(self, name):
        self.lines.append("  " + name + ":")

    def new_label(self, p="L"):
        self.label_n += 1
        return f"{p}{self.label_n}_{self.name}"

    def new_local(self, type="object"):
        idx = len(self.locals)
        self.locals.append(type)
        return idx

    def push_block(self, stmts=None):
        self.blocks.append({})
        scope = {}
        if stmts:
            for s in stmts:
                if isinstance(s, ast.Label):
                    scope[s.name] = self.new_label("lua_" + s.name)
        self.label_scopes.append(scope)

    def pop_block(self):
        self.blocks.pop()
        self.label_scopes.pop()

    def resolve_label(self, name):
        for scope in reversed(self.label_scopes):
            if name in scope:
                return scope[name]
        raise CodegenError(f"no visible label '{name}' for goto")

    # ---- variable resolution ----
    def find_local(self, name):
        for blk in reversed(self.blocks):
            if name in blk:
                return blk[name]
        return None

    def find_upval(self, name):
        if name in self.upval_set:
            return self.upval_set[name]
        if self.parent is None:
            return None
        if self.parent.find_local(name) is not None or \
           self.parent.find_upval(name) is not None:
            idx = len(self.upvals)
            self.upvals.append(name)
            self.upval_set[name] = idx
            return idx
        return None

    def _is_upval(self, name):
        """Read-only check: is `name` an upvalue (a local of some ancestor)?"""
        if name in self.upval_set:
            return True
        p = self.parent
        while p is not None:
            if p.find_local(name) is not None:
                return True
            p = p.parent
        return False

    def describe(self, node):
        """A Lua-style operand description ("global 'x'", "field 'y'"), or None."""
        if isinstance(node, ast.Name):
            if self.find_local(node.name) is not None:
                kind = "local"
            elif self._is_upval(node.name):
                kind = "upvalue"
            else:
                kind = "global"
            return f"{kind} '{node.name}'"
        if isinstance(node, ast.Index):
            # a.b -> field 'b'; a[k] with a dynamic key -> field '?' (like Lua)
            if isinstance(node.key, ast.String):
                return f"field '{node.key.value}'"
            return "field '?'"
        return None

    def declare_local(self, name):
        """Allocate a fresh cell slot; value to wrap must be on the stack."""
        self.emit(f"newobj instance void {CELL}::.ctor(object)")
        slot = self.new_local(f"class {CELL}")
        self.emit(f"stloc {slot}")
        self.blocks[-1][name] = slot
        return slot

    def load_cell(self, name):
        slot = self.find_local(name)
        if slot is not None:
            self.emit(f"ldloc {slot}")
            return True
        idx = self.find_upval(name)
        if idx is not None:
            self.emit("ldarg.0")
            self.emit(f"ldc.i4 {idx}")
            self.emit("ldelem.ref")
            self.emit(f"castclass {CELL}")
            return True
        return False

    def load_value(self, name):
        if self.load_cell(name):
            self.emit(f"ldfld object {CELL}::v")
        else:
            # free name == _ENV[name]; _ENV is an implicit (capturable) variable
            self.load_value("_ENV")
            self.emit(il_string(name))
            self.emit("call object Lua.RT::Index(object, object)")

    def store_value_from(self, name, temp_slot):
        if self.find_local(name) is not None or self.find_upval(name) is not None:
            self.load_cell(name)
            self.emit(f"ldloc {temp_slot}")
            self.emit(f"stfld object {CELL}::v")
        else:
            # free name == _ENV[name] = v
            self.load_value("_ENV")
            self.emit(il_string(name))
            self.emit(f"ldloc {temp_slot}")
            self.emit("call void Lua.RT::SetIndex(object, object, object)")

    # ---- statements ----
    def gen_block(self, stmts):
        self.push_block(stmts)
        for s in stmts:
            self.gen_stat(s)
        self.pop_block()

    def gen_stat(self, node):
        m = getattr(self, "st_" + type(node).__name__, None)
        if m is None:
            raise CodegenError(f"unsupported statement: {type(node).__name__}")
        m(node)

    def st_LocalAssign(self, node):
        arr = self.new_local("object[]")
        self.gen_exprlist(node.exprs)
        self.emit(f"stloc {arr}")
        for i, name in enumerate(node.names):
            self.emit(f"ldloc {arr}")
            self.emit(f"ldc.i4 {i}")
            self.emit("call object Lua.RT::Arg(object[], int32)")
            self.declare_local(name)

    def st_LocalFunction(self, node):
        # declare name first (nil) so the function can recurse on itself
        self.emit("ldnull")
        self.declare_local(node.name)
        self.gen_function(node.func)            # pushes closure
        tmp = self.new_local()
        self.emit(f"stloc {tmp}")
        self.store_value_from(node.name, tmp)

    def st_FunctionDecl(self, node):
        self.gen_function(node.func)
        tmp = self.new_local()
        self.emit(f"stloc {tmp}")
        self.assign_to(node.target, tmp)

    def st_Assign(self, node):
        # Lua resolves assignment targets before the right-hand side, so an
        # upvalue named on the LHS gets its index before ones used in the RHS.
        # Pre-register them here so upvalue order matches (debug.getupvalue).
        for tgt in node.targets:
            if isinstance(tgt, ast.Name) and self.find_local(tgt.name) is None:
                self.find_upval(tgt.name)
        # Lua evaluates every target's table and key expressions BEFORE any value
        # is assigned (so `i, a[i] = j, k` indexes with the OLD i). Pre-evaluate
        # Index targets into temps, then compute the values, then store.
        prepped = []
        for tgt in node.targets:
            if isinstance(tgt, ast.Index):
                self.gen_expr(tgt.obj)
                oslot = self.new_local()
                self.emit(f"stloc {oslot}")
                self.gen_expr(tgt.key)
                kslot = self.new_local()
                self.emit(f"stloc {kslot}")
                prepped.append((tgt, oslot, kslot))
            else:
                prepped.append((tgt, None, None))
        arr = self.new_local("object[]")
        self.gen_exprlist(node.exprs)
        self.emit(f"stloc {arr}")
        for i, (tgt, oslot, kslot) in enumerate(prepped):
            val = self.new_local()
            self.emit(f"ldloc {arr}")
            self.emit(f"ldc.i4 {i}")
            self.emit("call object Lua.RT::Arg(object[], int32)")
            self.emit(f"stloc {val}")
            if oslot is None:
                self.assign_to(tgt, val)
            else:
                self.emit(f"ldloc {oslot}")
                self.emit(f"ldloc {kslot}")
                self.emit(f"ldloc {val}")
                odesc = self.describe(tgt.obj)
                if odesc:
                    self.emit(il_string(odesc))
                    self.emit("call void Lua.RT::SetIndexH(object, object, object, string)")
                else:
                    self.emit("call void Lua.RT::SetIndex(object, object, object)")

    def assign_to(self, tgt, value_slot):
        if isinstance(tgt, ast.Name):
            self.store_value_from(tgt.name, value_slot)
        elif isinstance(tgt, ast.Index):
            self.gen_expr(tgt.obj)
            self.gen_expr(tgt.key)
            self.emit(f"ldloc {value_slot}")
            odesc = self.describe(tgt.obj)
            if odesc:
                self.emit(il_string(odesc))
                self.emit("call void Lua.RT::SetIndexH(object, object, object, string)")
            else:
                self.emit("call void Lua.RT::SetIndex(object, object, object)")
        else:
            raise CodegenError("invalid assignment target")

    def st_CallStat(self, node):
        self.gen_call(node.call)
        self.emit("pop")

    def st_Do(self, node):
        self.gen_block(node.body)

    def st_While(self, node):
        top = self.new_label("while")
        end = self.new_label("wend")
        self.label(top)
        self.gen_expr(node.cond)
        self.emit("call bool Lua.RT::Truthy(object)")
        self.emit(f"brfalse {end}")
        self.break_labels.append(end)
        self.gen_block(node.body)
        self.break_labels.pop()
        self.emit(f"br {top}")
        self.label(end)

    def st_Repeat(self, node):
        top = self.new_label("repeat")
        end = self.new_label("rend")
        self.label(top)
        self.push_block(node.body)
        self.break_labels.append(end)
        for s in node.body:
            self.gen_stat(s)
        self.break_labels.pop()
        self.gen_expr(node.cond)
        self.emit("call bool Lua.RT::Truthy(object)")
        self.pop_block()
        self.emit(f"brfalse {top}")
        self.label(end)

    def st_If(self, node):
        end = self.new_label("ifend")
        next_label = None
        for cond, body in node.clauses:
            if next_label is not None:
                self.label(next_label)
            next_label = self.new_label("elif")
            self.gen_expr(cond)
            self.emit("call bool Lua.RT::Truthy(object)")
            self.emit(f"brfalse {next_label}")
            self.gen_block(body)
            self.emit(f"br {end}")
        self.label(next_label)
        if node.orelse is not None:
            self.gen_block(node.orelse)
        self.label(end)

    def st_NumericFor(self, node):
        idx = self.new_local("float64")
        limit = self.new_local("float64")
        step = self.new_local("float64")
        self.gen_expr(node.start)
        self.emit('ldstr "initial value"')
        self.emit("call float64 Lua.RT::ForNum(object, string)")
        self.emit(f"stloc {idx}")
        self.gen_expr(node.stop)
        self.emit('ldstr "limit"')
        self.emit("call float64 Lua.RT::ForNum(object, string)")
        self.emit(f"stloc {limit}")
        if node.step is not None:
            self.gen_expr(node.step)
            self.emit('ldstr "step"')
            self.emit("call float64 Lua.RT::ForNum(object, string)")
        else:
            self.emit("ldc.r8 1.0")
        self.emit(f"stloc {step}")

        top = self.new_label("for")
        end = self.new_label("forend")
        body = self.new_label("forbody")
        neg = self.new_label("forneg")
        self.label(top)
        self.emit(f"ldloc {step}")
        self.emit("ldc.r8 0.0")
        self.emit(f"blt {neg}")
        self.emit(f"ldloc {idx}")
        self.emit(f"ldloc {limit}")
        self.emit(f"bgt {end}")
        self.emit(f"br {body}")
        self.label(neg)
        self.emit(f"ldloc {idx}")
        self.emit(f"ldloc {limit}")
        self.emit(f"blt {end}")
        self.label(body)
        self.push_block(node.body)
        self.emit(f"ldloc {idx}")
        self.emit(f"box {D}")
        self.declare_local(node.var)
        self.break_labels.append(end)
        for s in node.body:
            self.gen_stat(s)
        self.break_labels.pop()
        self.pop_block()
        self.emit(f"ldloc {idx}")
        self.emit(f"ldloc {step}")
        self.emit("add")
        self.emit(f"stloc {idx}")
        self.emit(f"br {top}")
        self.label(end)

    def st_GenericFor(self, node):
        state = self.new_local("object[]")
        self.gen_exprlist(node.exprs)
        self.emit(f"stloc {state}")
        f = self.new_local()      # iterator function
        s = self.new_local()      # state
        ctrl = self.new_local()   # control var
        for slot, i in ((f, 0), (s, 1), (ctrl, 2)):
            self.emit(f"ldloc {state}")
            self.emit(f"ldc.i4 {i}")
            self.emit("call object Lua.RT::Arg(object[], int32)")
            self.emit(f"stloc {slot}")

        top = self.new_label("gfor")
        end = self.new_label("gforend")
        self.label(top)
        # res = f(s, ctrl)
        res = self.new_local("object[]")
        self.emit(f"ldloc {f}")
        self.emit("ldc.i4.2")
        self.emit("newarr " + OBJ)
        self.emit("dup ldc.i4.0 ldloc " + str(s) + " stelem.ref")
        self.emit("dup ldc.i4.1 ldloc " + str(ctrl) + " stelem.ref")
        self.emit("call object[] Lua.RT::Call(object, object[])")
        self.emit(f"stloc {res}")
        # first = res[0]; if nil -> end ; else ctrl = first
        first = self.new_local()
        self.emit(f"ldloc {res}")
        self.emit("ldc.i4.0")
        self.emit("call object Lua.RT::Arg(object[], int32)")
        self.emit(f"stloc {first}")
        self.emit(f"ldloc {first}")
        self.emit(f"brfalse {end}")
        self.emit(f"ldloc {first}")
        self.emit(f"stloc {ctrl}")
        # bind loop names
        self.push_block(node.body)
        for i, nm in enumerate(node.names):
            self.emit(f"ldloc {res}")
            self.emit(f"ldc.i4 {i}")
            self.emit("call object Lua.RT::Arg(object[], int32)")
            self.declare_local(nm)
        self.break_labels.append(end)
        for st in node.body:
            self.gen_stat(st)
        self.break_labels.pop()
        self.pop_block()
        self.emit(f"br {top}")
        self.label(end)

    def st_Break(self, node):
        if not self.break_labels:
            raise CodegenError("break outside loop")
        self.emit(f"br {self.break_labels[-1]}")

    def st_Return(self, node):
        if self.is_main:
            for e in node.exprs:
                self.gen_expr(e)
                self.emit("pop")
            self.emit("ret")
        elif len(node.exprs) == 1 and isinstance(node.exprs[0], (ast.Call, ast.MethodCall)):
            # `return f(args)` is a tail call: forward the call's results directly
            # with a proper tail call (no Cat wrapper) so recursion stays flat.
            self.gen_call(node.exprs[0], tail=True)
            self.emit("ret")
        else:
            self.gen_exprlist(node.exprs)
            self.emit("ret")

    def st_Label(self, node):
        self.label(self.resolve_label(node.name))

    def st_Goto(self, node):
        self.emit(f"br {self.resolve_label(node.label)}")

    # ---- expression lists / multi values ----
    def gen_exprlist(self, exprs):
        """Leave an object[] of all values (last expr expanded) on the stack."""
        if not exprs:
            self.emit("ldsfld object[] Lua.RT::EMPTY")
            return
        last = exprs[-1]
        head = exprs[:-1]
        if isinstance(last, MULTI_NODES):
            # build head array (singles) then Cat with expanded tail
            self.build_single_array(head)
            self.gen_multi(last)
            self.emit("call object[] Lua.RT::Cat(object[], object[])")
        else:
            self.build_single_array(exprs)

    def build_single_array(self, exprs):
        n = len(exprs)
        self.emit(f"ldc.i4 {n}")
        self.emit("newarr " + OBJ)
        for i, e in enumerate(exprs):
            self.emit("dup")
            self.emit(f"ldc.i4 {i}")
            self.gen_expr(e)
            self.emit("stelem.ref")

    def gen_multi(self, node):
        """Leave object[] for a (possibly) multi-valued expression."""
        if isinstance(node, (ast.Call, ast.MethodCall)):
            self.gen_call(node)
        elif isinstance(node, ast.Vararg):
            if self.vararg_slot is None:
                raise CodegenError("cannot use '...' outside a vararg function")
            self.emit(f"ldloc {self.vararg_slot}")
        else:
            self.gen_expr(node)
            self.emit("call object[] Lua.RT::One(object)")

    # ---- expressions (each leaves exactly one object) ----
    def gen_expr(self, node):
        m = getattr(self, "ex_" + type(node).__name__, None)
        if m is None:
            raise CodegenError(f"unsupported expression: {type(node).__name__}")
        m(node)

    def ex_Nil(self, n):
        self.emit("ldnull")

    def ex_True_(self, n):
        self.emit("ldc.i4.1")
        self.emit(f"box {B}")

    def ex_False_(self, n):
        self.emit("ldc.i4.0")
        self.emit(f"box {B}")

    def ex_Number(self, n):
        self.emit(il_double(n.value))
        self.emit(f"box {D}")

    def ex_String(self, n):
        self.emit(il_string(n.value))

    def ex_Paren(self, n):
        self.gen_expr(n.expr)

    def ex_Vararg(self, n):
        if self.vararg_slot is None:
            raise CodegenError("cannot use '...' outside a vararg function")
        self.emit(f"ldloc {self.vararg_slot}")
        self.emit("call object Lua.RT::First(object[])")

    def ex_Name(self, n):
        self.load_value(n.name)

    def ex_Index(self, n):
        self.gen_expr(n.obj)
        self.gen_expr(n.key)
        odesc = self.describe(n.obj)
        if odesc:
            self.emit(il_string(odesc))
            self.emit("call object Lua.RT::IndexH(object, object, string)")
        else:
            self.emit("call object Lua.RT::Index(object, object)")

    def ex_Call(self, n):
        self.gen_call(n)
        self.emit("call object Lua.RT::First(object[])")

    def ex_MethodCall(self, n):
        self.gen_call(n)
        self.emit("call object Lua.RT::First(object[])")

    def ex_Function(self, n):
        self.gen_function(n)

    def ex_Table(self, n):
        self.emit("newobj instance void Lua.Table::.ctor()")
        pos = 1
        fields = n.fields
        for k, field in enumerate(fields):
            is_last = (k == len(fields) - 1)
            if field[0] == "pos":
                if is_last and isinstance(field[1], MULTI_NODES):
                    # expand multi values into consecutive indices
                    self.emit("dup")            # table
                    self.emit(f"ldc.i4 {pos}")
                    self.gen_multi(field[1])
                    self.emit("call void Lua.RT::AppendList(class Lua.Table, int32, object[])")
                else:
                    self.emit("dup")
                    self.emit(il_double(float(pos)))
                    self.emit(f"box {D}")
                    self.gen_expr(field[1])
                    self.emit("callvirt instance void Lua.Table::Set(object, object)")
                    pos += 1
            elif field[0] == "named":
                self.emit("dup")
                self.emit(il_string(field[1]))
                self.gen_expr(field[2])
                self.emit("callvirt instance void Lua.Table::Set(object, object)")
            else:  # expr key
                self.emit("dup")
                self.gen_expr(field[1])
                self.gen_expr(field[2])
                self.emit("callvirt instance void Lua.Table::Set(object, object)")

    BIN_HELPER = {
        "+": "Add", "-": "Sub", "*": "Mul", "/": "Div", "//": "IDiv",
        "%": "Mod", "^": "Pow", "..": "Concat",
        "==": "Eq", "~=": "Ne", "<": "Lt", "<=": "Le", ">": "Gt", ">=": "Ge",
    }

    def ex_BinOp(self, n):
        if n.op == "and":
            end = self.new_label("and")
            self.gen_expr(n.left)
            self.emit("dup")
            self.emit("call bool Lua.RT::Truthy(object)")
            self.emit(f"brfalse {end}")
            self.emit("pop")
            self.gen_expr(n.right)
            self.label(end)
            return
        if n.op == "or":
            end = self.new_label("or")
            self.gen_expr(n.left)
            self.emit("dup")
            self.emit("call bool Lua.RT::Truthy(object)")
            self.emit(f"brtrue {end}")
            self.emit("pop")
            self.gen_expr(n.right)
            self.label(end)
            return
        helper = self.BIN_HELPER.get(n.op)
        if helper is None:
            raise CodegenError(f"unsupported binary op {n.op}")
        self.gen_expr(n.left)
        self.gen_expr(n.right)
        # arithmetic and concat carry operand descriptions for Lua-style errors
        # ("attempt to perform arithmetic on a nil value (global 'x')").
        if n.op in self.DESC_BINOPS:
            self._emit_desc(n.left)
            self._emit_desc(n.right)
            self.emit(f"call object Lua.RT::{helper}(object, object, string, string)")
        else:
            self.emit(f"call object Lua.RT::{helper}(object, object)")

    DESC_BINOPS = {"+", "-", "*", "/", "//", "%", "^", ".."}

    def _emit_desc(self, node):
        d = self.describe(node)
        self.emit(il_string(d) if d else "ldnull")

    def ex_UnOp(self, n):
        self.gen_expr(n.operand)
        if n.op == "-":
            self._emit_desc(n.operand)
            self.emit("call object Lua.RT::Neg(object, string)")
        elif n.op == "not":
            self.emit("call object Lua.RT::Not(object)")
        elif n.op == "#":
            self._emit_desc(n.operand)
            self.emit("call object Lua.RT::Len(object, string)")
        else:
            raise CodegenError(f"unsupported unary op {n.op}")

    # ---- calls (leave object[]) ----
    def gen_call(self, node, tail=False):
        if isinstance(node, ast.MethodCall):
            self.gen_expr(node.obj)
            objslot = self.new_local()
            self.emit(f"stloc {objslot}")
            self.emit(f"ldloc {objslot}")
            self.emit(il_string(node.method))
            # index the receiver for the method; describe it if it might be nil
            odesc = self.describe(node.obj)
            if odesc:
                self.emit(il_string(odesc))
                self.emit("call object Lua.RT::IndexH(object, object, string)")
            else:
                self.emit("call object Lua.RT::Index(object, object)")
            args = [_SlotExpr(objslot)] + list(node.args)
            self.gen_exprlist(args)
            hint = f"method '{node.method}'"
        else:
            self.gen_expr(node.func)
            self.gen_exprlist(node.args)
            hint = self.describe(node.func)
        # `tail.` lets the CLR reuse the frame for a proper tail call, so deep
        # tail recursion (Lua guarantees it) doesn't overflow the .NET stack.
        # CallH (which adds a callee description to a "call" error) also tail-calls
        # through, so descriptive errors and TCO coexist. Non-tail sites use CallN,
        # which additionally tracks the callee name for debug.getinfo(l, "n") —
        # tail calls don't (a tail call loses its name, exactly like Lua).
        if hint is None:
            prefix = "tail. " if tail else ""
            self.emit(prefix + "call object[] Lua.RT::Call(object, object[])")
        elif tail:
            self.emit(il_string(hint))
            self.emit("tail. call object[] Lua.RT::CallH(object, object[], string)")
        else:
            self.emit(il_string(hint))
            self.emit("call object[] Lua.RT::CallN(object, object[], string)")

    # ---- nested function definition ----
    def gen_function(self, fnode):
        child = FuncGen(self.compiler, parent=self,
                        params=fnode.params, is_vararg=fnode.is_vararg,
                        name=self.compiler.new_func_name())
        child.compile_function_body(fnode)
        # emit the child method
        self.compiler.methods.append(child.render_function())
        # build the closure in *this* function
        ups = child.upvals
        self.emit(f"ldc.i4 {len(ups)}")
        self.emit("newarr " + OBJ)
        for i, name in enumerate(ups):
            self.emit("dup")
            self.emit(f"ldc.i4 {i}")
            if not self.load_cell(name):
                raise CodegenError(f"cannot capture upvalue {name!r}")
            self.emit("stelem.ref")
        # fn delegate
        upslot = self.new_local("object[]")
        self.emit(f"stloc {upslot}")
        self.emit("ldnull")
        self.emit(f"ldftn object[] Lua.Program::{child.name}(object[], object[])")
        self.emit("newobj instance void Lua.Func::.ctor(object, native int)")
        self.emit(f"ldloc {upslot}")
        self.emit("newobj instance void Lua.Closure::.ctor(class Lua.Func, object[])")
        # record upvalue names on the closure (for debug.getupvalue/setupvalue)
        if ups:
            self.emit("dup")
            self.emit(f"ldc.i4 {len(ups)}")
            self.emit("newarr " + OBJ)
            for i, name in enumerate(ups):
                self.emit("dup")
                self.emit(f"ldc.i4 {i}")
                self.emit(il_string(name))
                self.emit("stelem.ref")
            self.emit("stfld object[] Lua.Closure::upnames")

    def compile_function_body(self, fnode):
        # bind parameters from args
        for i, p in enumerate(self.params):
            self.emit("ldarg.1")
            self.emit(f"ldc.i4 {i}")
            self.emit("call object Lua.RT::Arg(object[], int32)")
            self.declare_local(p)
        if self.is_vararg:
            self.emit("ldarg.1")
            self.emit(f"ldc.i4 {len(self.params)}")
            self.emit("call object[] Lua.RT::Rest(object[], int32)")
            self.vararg_slot = self.new_local("object[]")
            self.emit(f"stloc {self.vararg_slot}")
        self.push_block(fnode.body)
        for s in fnode.body:
            self.gen_stat(s)
        self.pop_block()

    # ---- rendering ----
    def _maxstack(self):
        # Net stack depth never exceeds the number of emitted instructions
        # (each pushes at most one net slot); this is a safe upper bound.
        return min(65535, max(8, len(self.lines)))

    def render_main(self):
        head = [
            ".method public static void Main() cil managed",
            "{",
            "  .entrypoint",
            f"  .maxstack {self._maxstack()}",
        ]
        if self.locals:
            head.append("  .locals init (" + self._locals_decl() + ")")
        body = list(self.lines)
        body.append("    ret")
        body.append("}")
        return "\n".join(head + body)

    def render_function(self):
        head = [
            f".method public static object[] {self.name}(object[] upvals, object[] args) cil managed",
            "{",
            f"  .maxstack {self._maxstack()}",
        ]
        if self.locals:
            head.append("  .locals init (" + self._locals_decl() + ")")
        body = list(self.lines)
        body.append("    ldsfld object[] Lua.RT::EMPTY")
        body.append("    ret")
        body.append("}")
        return "\n".join(head + body)

    def _locals_decl(self):
        return ", ".join(f"{t} V{i}" for i, t in enumerate(self.locals))


class _SlotExpr(ast.Node):
    _fields = ("slot",)


def _ex_SlotExpr(self, n):
    self.emit(f"ldloc {n.slot}")


FuncGen.ex__SlotExpr = _ex_SlotExpr
