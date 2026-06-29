"""Recursive-descent parser for Lua -> AST."""

from . import ast
from .lexer import Lexer


class ParseError(Exception):
    pass


# Binary operator precedence (left, right binding power). Lua reference manual.
BINPRI = {
    "or": (1, 1),
    "and": (2, 2),
    "<": (3, 3), ">": (3, 3), "<=": (3, 3), ">=": (3, 3), "~=": (3, 3), "==": (3, 3),
    "|": (4, 4),
    "~": (5, 5),
    "&": (6, 6),
    "<<": (7, 7), ">>": (7, 7),
    "..": (9, 8),      # right associative
    "+": (10, 10), "-": (10, 10),
    "*": (11, 11), "/": (11, 11), "//": (11, 11), "%": (11, 11),
    "^": (14, 13),     # right associative, binds tighter than unary
}
UNARY_PRI = 12
UNARY_OPS = {"not", "-", "#", "~"}


class Parser:
    def __init__(self, tokens, filename="<input>"):
        self.toks = tokens
        self.i = 0
        self.filename = filename

    # ---- token helpers ----
    def cur(self):
        return self.toks[self.i]

    def error(self, msg, tok=None):
        tok = tok or self.cur()
        raise ParseError(f"{self.filename}:{tok.line}: {msg} (near {tok.value!r})")

    def advance(self):
        t = self.toks[self.i]
        self.i += 1
        return t

    def check(self, type, value=None):
        t = self.cur()
        if t.type != type:
            return False
        if value is not None and t.value != value:
            return False
        return True

    def accept(self, type, value=None):
        if self.check(type, value):
            return self.advance()
        return None

    def expect(self, type, value=None):
        if not self.check(type, value):
            want = value if value is not None else type
            self.error(f"expected {want!r}")
        return self.advance()

    def expect_kw(self, kw):
        return self.expect("keyword", kw)

    def is_kw(self, *kws):
        t = self.cur()
        return t.type == "keyword" and t.value in kws

    def is_op(self, *ops):
        t = self.cur()
        return t.type == "op" and t.value in ops

    # ---- entry ----
    def parse_chunk(self):
        body = self.block()
        if not self.check("eof"):
            self.error("unexpected token after chunk")
        return ast.Chunk(body)

    BLOCK_END = {"end", "else", "elseif", "until"}

    def block(self):
        stmts = []
        while True:
            t = self.cur()
            if t.type == "eof":
                break
            if t.type == "keyword" and t.value in self.BLOCK_END:
                break
            if t.type == "keyword" and t.value == "return":
                stmts.append(self.return_stat())
                break
            s = self.statement()
            if s is not None:
                stmts.append(s)
        return stmts

    # ---- statements ----
    def statement(self):
        t = self.cur()
        if t.type == "op" and t.value == ";":
            self.advance()
            return None
        if t.type == "op" and t.value == "::":
            return self.label_stat()
        if t.type == "keyword":
            kw = t.value
            if kw == "break":
                self.advance()
                return ast.Break(line=t.line)
            if kw == "goto":
                self.advance()
                name = self.expect("name").value
                return ast.Goto(name, line=t.line)
            if kw == "do":
                self.advance()
                body = self.block()
                self.expect_kw("end")
                return ast.Do(body, line=t.line)
            if kw == "while":
                return self.while_stat()
            if kw == "repeat":
                return self.repeat_stat()
            if kw == "if":
                return self.if_stat()
            if kw == "for":
                return self.for_stat()
            if kw == "function":
                return self.function_stat()
            if kw == "local":
                return self.local_stat()
        # expression statement: assignment or call
        return self.expr_stat()

    def label_stat(self):
        t = self.expect("op", "::")
        name = self.expect("name").value
        self.expect("op", "::")
        return ast.Label(name, line=t.line)

    def return_stat(self):
        t = self.expect_kw("return")
        exprs = []
        if not (self.cur().type == "eof" or
                (self.cur().type == "keyword" and self.cur().value in self.BLOCK_END) or
                self.is_op(";")):
            exprs = self.expr_list()
        self.accept("op", ";")
        return ast.Return(exprs, line=t.line)

    def while_stat(self):
        t = self.expect_kw("while")
        cond = self.expr()
        self.expect_kw("do")
        body = self.block()
        self.expect_kw("end")
        return ast.While(cond, body, line=t.line)

    def repeat_stat(self):
        t = self.expect_kw("repeat")
        body = self.block()
        self.expect_kw("until")
        cond = self.expr()
        return ast.Repeat(body, cond, line=t.line)

    def if_stat(self):
        t = self.expect_kw("if")
        clauses = []
        cond = self.expr()
        self.expect_kw("then")
        body = self.block()
        clauses.append((cond, body))
        while self.is_kw("elseif"):
            self.advance()
            c = self.expr()
            self.expect_kw("then")
            b = self.block()
            clauses.append((c, b))
        orelse = None
        if self.accept("keyword", "else"):
            orelse = self.block()
        self.expect_kw("end")
        return ast.If(clauses, orelse, line=t.line)

    def for_stat(self):
        t = self.expect_kw("for")
        name = self.expect("name").value
        if self.is_op("="):
            self.advance()
            start = self.expr()
            self.expect("op", ",")
            stop = self.expr()
            step = None
            if self.accept("op", ","):
                step = self.expr()
            self.expect_kw("do")
            body = self.block()
            self.expect_kw("end")
            return ast.NumericFor(name, start, stop, step, body, line=t.line)
        # generic for
        names = [name]
        while self.accept("op", ","):
            names.append(self.expect("name").value)
        self.expect_kw("in")
        exprs = self.expr_list()
        self.expect_kw("do")
        body = self.block()
        self.expect_kw("end")
        return ast.GenericFor(names, exprs, body, line=t.line)

    def function_stat(self):
        t = self.expect_kw("function")
        # funcname: Name {'.' Name} [':' Name]
        target = ast.Name(self.expect("name").value, line=t.line)
        is_method = False
        while self.is_op("."):
            self.advance()
            key = self.expect("name").value
            target = ast.Index(target, ast.String(key), line=t.line)
        if self.accept("op", ":"):
            key = self.expect("name").value
            target = ast.Index(target, ast.String(key), line=t.line)
            is_method = True
        func = self.function_body(is_method, t.line)
        return ast.FunctionDecl(target, is_method, func, line=t.line)

    def local_stat(self):
        t = self.expect_kw("local")
        if self.accept("keyword", "function"):
            name = self.expect("name").value
            func = self.function_body(False, t.line)
            return ast.LocalFunction(name, func, line=t.line)
        names = [self.expect("name").value]
        # optional attribs <const>/<close>
        self._skip_attrib()
        while self.accept("op", ","):
            names.append(self.expect("name").value)
            self._skip_attrib()
        exprs = []
        if self.accept("op", "="):
            exprs = self.expr_list()
        return ast.LocalAssign(names, exprs, line=t.line)

    def _skip_attrib(self):
        if self.is_op("<"):
            self.advance()
            self.expect("name")
            self.expect("op", ">")

    def function_body(self, is_method, line):
        self.expect("op", "(")
        params = []
        is_vararg = False
        if is_method:
            params.append("self")
        if not self.is_op(")"):
            while True:
                if self.is_op("..."):
                    self.advance()
                    is_vararg = True
                    break
                params.append(self.expect("name").value)
                if not self.accept("op", ","):
                    break
        self.expect("op", ")")
        body = self.block()
        self.expect_kw("end")
        return ast.Function(params, is_vararg, body, line=line)

    def expr_stat(self):
        line = self.cur().line
        first = self.suffixed_expr()
        if self.is_op("=", ","):
            targets = [first]
            while self.accept("op", ","):
                targets.append(self.suffixed_expr())
            self.expect("op", "=")
            exprs = self.expr_list()
            for tg in targets:
                if not isinstance(tg, (ast.Name, ast.Index)):
                    self.error("cannot assign to this expression")
            return ast.Assign(targets, exprs, line=line)
        if isinstance(first, (ast.Call, ast.MethodCall)):
            return ast.CallStat(first, line=line)
        self.error("syntax error: expected statement")

    # ---- expressions ----
    def expr_list(self):
        exprs = [self.expr()]
        while self.accept("op", ","):
            exprs.append(self.expr())
        return exprs

    def expr(self, limit=0):
        t = self.cur()
        if (t.type == "keyword" and t.value == "not") or \
           (t.type == "op" and t.value in ("-", "#", "~")):
            op = t.value
            self.advance()
            operand = self.expr(UNARY_PRI)
            left = ast.UnOp(op, operand, line=t.line)
        else:
            left = self.simple_expr()
        while True:
            t = self.cur()
            op = None
            if t.type == "op" and t.value in BINPRI:
                op = t.value
            elif t.type == "keyword" and t.value in ("and", "or"):
                op = t.value
            if op is None:
                break
            lp, rp = BINPRI[op]
            if lp <= limit:
                break
            self.advance()
            right = self.expr(rp)
            left = ast.BinOp(op, left, right, line=t.line)
        return left

    def simple_expr(self):
        t = self.cur()
        if t.type == "number":
            self.advance()
            return ast.Number(t.value, line=t.line)
        if t.type == "string":
            self.advance()
            return ast.String(t.value, line=t.line)
        if t.type == "keyword":
            if t.value == "nil":
                self.advance(); return ast.Nil(line=t.line)
            if t.value == "true":
                self.advance(); return ast.True_(line=t.line)
            if t.value == "false":
                self.advance(); return ast.False_(line=t.line)
            if t.value == "function":
                self.advance()
                return self.function_body(False, t.line)
        if self.is_op("..."):
            self.advance()
            return ast.Vararg(line=t.line)
        if self.is_op("{"):
            return self.table_constructor()
        return self.suffixed_expr()

    def primary_expr(self):
        t = self.cur()
        if self.is_op("("):
            self.advance()
            e = self.expr()
            self.expect("op", ")")
            # parenthesized: truncates multret -> wrap marker via Paren? Keep simple.
            return Paren(e, line=t.line)
        if t.type == "name":
            self.advance()
            return ast.Name(t.value, line=t.line)
        self.error("unexpected symbol")

    def suffixed_expr(self):
        e = self.primary_expr()
        while True:
            t = self.cur()
            if self.is_op("."):
                self.advance()
                key = self.expect("name").value
                e = ast.Index(e, ast.String(key), line=t.line)
            elif self.is_op("["):
                self.advance()
                key = self.expr()
                self.expect("op", "]")
                e = ast.Index(e, key, line=t.line)
            elif self.is_op(":"):
                self.advance()
                method = self.expect("name").value
                args = self.call_args()
                e = ast.MethodCall(e, method, args, line=t.line)
            elif self.is_op("(") or self.is_op("{") or t.type == "string":
                args = self.call_args()
                e = ast.Call(e, args, line=t.line)
            else:
                break
        return e

    def call_args(self):
        t = self.cur()
        if t.type == "string":
            self.advance()
            return [ast.String(t.value, line=t.line)]
        if self.is_op("{"):
            return [self.table_constructor()]
        self.expect("op", "(")
        args = []
        if not self.is_op(")"):
            args = self.expr_list()
        self.expect("op", ")")
        return args

    def table_constructor(self):
        t = self.expect("op", "{")
        fields = []
        while not self.is_op("}"):
            if self.is_op("["):
                self.advance()
                key = self.expr()
                self.expect("op", "]")
                self.expect("op", "=")
                val = self.expr()
                fields.append(("expr", key, val))
            elif self.cur().type == "name" and self.toks[self.i + 1].type == "op" \
                    and self.toks[self.i + 1].value == "=":
                key = self.advance().value
                self.advance()  # '='
                val = self.expr()
                fields.append(("named", key, val))
            else:
                val = self.expr()
                fields.append(("pos", val))
            if not (self.accept("op", ",") or self.accept("op", ";")):
                break
        self.expect("op", "}")
        return ast.Table(fields, line=t.line)


class Paren(ast.Node):
    _fields = ("expr",)


def parse(src, filename="<input>"):
    tokens = Lexer(src, filename).tokenize()
    return Parser(tokens, filename).parse_chunk()
