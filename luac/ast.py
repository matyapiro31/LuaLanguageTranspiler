"""Lua AST node definitions."""


class Node:
    _fields = ()

    def __init__(self, *args, line=0):
        for name, val in zip(self._fields, args):
            setattr(self, name, val)
        self.line = line

    def __repr__(self):
        parts = ", ".join(f"{f}={getattr(self, f)!r}" for f in self._fields)
        return f"{type(self).__name__}({parts})"


# ---- Statements ----
class Chunk(Node):
    _fields = ("body",)            # list of statements


class LocalAssign(Node):
    _fields = ("names", "exprs")   # names: [str], exprs: [Node]


class Assign(Node):
    _fields = ("targets", "exprs")  # targets: [Name|Index], exprs: [Node]


class CallStat(Node):
    _fields = ("call",)            # Call or MethodCall expression


class Do(Node):
    _fields = ("body",)


class While(Node):
    _fields = ("cond", "body")


class Repeat(Node):
    _fields = ("body", "cond")


class If(Node):
    _fields = ("clauses", "orelse")  # clauses: [(cond, body)], orelse: body|None


class NumericFor(Node):
    _fields = ("var", "start", "stop", "step", "body")


class GenericFor(Node):
    _fields = ("names", "exprs", "body")


class FunctionDecl(Node):
    # name target (Name or Index chain), is_method, function expr
    _fields = ("target", "is_method", "func")


class LocalFunction(Node):
    _fields = ("name", "func")


class Return(Node):
    _fields = ("exprs",)


class Break(Node):
    _fields = ()


class Goto(Node):
    _fields = ("label",)


class Label(Node):
    _fields = ("name",)


# ---- Expressions ----
class Nil(Node):
    _fields = ()


class True_(Node):
    _fields = ()


class False_(Node):
    _fields = ()


class Number(Node):
    _fields = ("value",)


class String(Node):
    _fields = ("value",)


class Vararg(Node):
    _fields = ()


class Name(Node):
    _fields = ("name",)


class Index(Node):
    _fields = ("obj", "key")       # obj[key]


class Call(Node):
    _fields = ("func", "args")     # func(args)


class MethodCall(Node):
    _fields = ("obj", "method", "args")  # obj:method(args)


class Function(Node):
    _fields = ("params", "is_vararg", "body")


class Table(Node):
    # fields: list of ("pos", value) | ("named", keystr, value) | ("expr", keyexpr, value)
    _fields = ("fields",)


class BinOp(Node):
    _fields = ("op", "left", "right")


class UnOp(Node):
    _fields = ("op", "operand")
