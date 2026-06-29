"""Lua lexer: source text -> token stream."""

KEYWORDS = {
    "and", "break", "do", "else", "elseif", "end", "false", "for",
    "function", "goto", "if", "in", "local", "nil", "not", "or",
    "repeat", "return", "then", "true", "until", "while",
}

# Multi-char operators, longest first.
SYMBOLS = [
    "...", "..", "==", "~=", "<=", ">=", "//", "::",
    "+", "-", "*", "/", "%", "^", "#", "&", "~", "|", "<", ">", "=",
    "(", ")", "{", "}", "[", "]", ";", ":", ",", ".",
]


class Token:
    __slots__ = ("type", "value", "line")

    def __init__(self, type, value, line):
        self.type = type      # 'name','number','string','keyword','op','eof'
        self.value = value
        self.line = line

    def __repr__(self):
        return f"Token({self.type!r}, {self.value!r}, line={self.line})"


class LexError(Exception):
    pass


class Lexer:
    def __init__(self, src, filename="<input>"):
        # Lua skips a leading shebang line (first char '#').
        if src.startswith("#"):
            nl = src.find("\n")
            src = src[nl:] if nl != -1 else ""
        self.src = src
        self.filename = filename
        self.pos = 0
        self.line = 1
        self.n = len(src)

    def error(self, msg):
        raise LexError(f"{self.filename}:{self.line}: {msg}")

    def peek(self, off=0):
        i = self.pos + off
        return self.src[i] if i < self.n else ""

    def advance(self):
        c = self.src[self.pos]
        self.pos += 1
        if c == "\n":
            self.line += 1
        return c

    def tokenize(self):
        tokens = []
        while True:
            tok = self.next_token()
            tokens.append(tok)
            if tok.type == "eof":
                break
        return tokens

    def next_token(self):
        self.skip_trivia()
        if self.pos >= self.n:
            return Token("eof", None, self.line)
        c = self.peek()
        line = self.line
        if c.isalpha() or c == "_":
            return self.read_name()
        if c.isdigit() or (c == "." and self.peek(1).isdigit()):
            return self.read_number()
        if c == '"' or c == "'":
            return self.read_string(c)
        if c == "[" and self.peek(1) in ("[", "="):
            ls = self.try_long_bracket()
            if ls is not None:
                return Token("string", ls, line)
        # symbols
        for sym in SYMBOLS:
            if self.src.startswith(sym, self.pos):
                for _ in sym:
                    self.advance()
                return Token("op", sym, line)
        self.error(f"unexpected character {c!r}")

    def skip_trivia(self):
        while self.pos < self.n:
            c = self.peek()
            if c in " \t\r\n":
                self.advance()
            elif c == "-" and self.peek(1) == "-":
                self.advance()
                self.advance()
                # long comment?
                if self.peek() == "[":
                    saved = self.pos
                    ls = self.try_long_bracket()
                    if ls is not None:
                        continue
                    self.pos = saved
                # line comment
                while self.pos < self.n and self.peek() != "\n":
                    self.advance()
            else:
                break

    def read_name(self):
        line = self.line
        start = self.pos
        while self.pos < self.n and (self.peek().isalnum() or self.peek() == "_"):
            self.advance()
        word = self.src[start:self.pos]
        if word in KEYWORDS:
            return Token("keyword", word, line)
        return Token("name", word, line)

    def read_number(self):
        line = self.line
        start = self.pos
        if self.peek() == "0" and self.peek(1) in ("x", "X"):
            self.advance(); self.advance()
            while self.pos < self.n and (self.peek() in "0123456789abcdefABCDEF.pP" or
                                         (self.peek() in "+-" and self.src[self.pos-1] in "pP")):
                self.advance()
            text = self.src[start:self.pos]
            return Token("number", self._parse_number(text), line)
        while self.pos < self.n and (self.peek().isdigit() or self.peek() in ".eE" or
                                     (self.peek() in "+-" and self.src[self.pos-1] in "eE")):
            self.advance()
        text = self.src[start:self.pos]
        return Token("number", self._parse_number(text), line)

    def _parse_number(self, text):
        try:
            if text.lower().startswith("0x"):
                if any(ch in text.lower() for ch in (".", "p")):
                    return float.fromhex(text)
                return float(int(text, 16))
            return float(text)
        except ValueError:
            self.error(f"malformed number near {text!r}")

    ESCAPES = {
        "a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r",
        "t": "\t", "v": "\v", "\\": "\\", '"': '"', "'": "'", "\n": "\n",
    }

    def read_string(self, quote):
        line = self.line
        self.advance()  # opening quote
        out = []
        while True:
            if self.pos >= self.n:
                self.error("unfinished string")
            c = self.peek()
            if c == quote:
                self.advance()
                break
            if c == "\n":
                self.error("unfinished string")
            if c == "\\":
                self.advance()
                e = self.peek()
                if e in self.ESCAPES:
                    out.append(self.ESCAPES[e])
                    self.advance()
                elif e == "x":
                    self.advance()
                    hexd = ""
                    for _ in range(2):
                        if self.peek() in "0123456789abcdefABCDEF":
                            hexd += self.advance()
                    out.append(chr(int(hexd, 16)))
                elif e == "z":
                    self.advance()
                    while self.pos < self.n and self.peek() in " \t\r\n":
                        self.advance()
                elif e.isdigit():
                    dec = ""
                    for _ in range(3):
                        if self.peek().isdigit():
                            dec += self.advance()
                        else:
                            break
                    out.append(chr(int(dec)))
                else:
                    self.error(f"invalid escape sequence '\\{e}'")
            else:
                out.append(self.advance())
        return Token("string", "".join(out), line)

    def try_long_bracket(self):
        """Parse a long bracket [[...]] / [=[...]=]. Returns content or None."""
        start = self.pos
        if self.peek() != "[":
            return None
        self.advance()
        level = 0
        while self.peek() == "=":
            level += 1
            self.advance()
        if self.peek() != "[":
            self.pos = start
            return None
        self.advance()
        # skip first newline immediately following opening
        if self.peek() == "\r":
            self.advance()
        if self.peek() == "\n":
            self.advance()
        close = "]" + "=" * level + "]"
        content_start = self.pos
        idx = self.src.find(close, self.pos)
        if idx == -1:
            self.error("unfinished long bracket")
        content = self.src[content_start:idx]
        # advance pos and line count
        for _ in range(idx + len(close) - self.pos):
            self.advance()
        return content
