"""Indentation-aware lexer for AchillesPY."""

from __future__ import annotations

from typing import Any

from .errors import LexError
from .tokens import KEYWORDS, Token, TokenType

_ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "\\": "\\",
    '"': '"',
    "'": "'",
    "{": "{",
    "}": "}",
    "0": "\0",
}

_TWO_CHAR_OPS = {
    "|>": TokenType.PIPE_GT,
    "=>": TokenType.FAT_ARROW,
    "->": TokenType.ARROW,
    "//": TokenType.FLOOR_DIV,
    "**": TokenType.POWER,
    "==": TokenType.EQ_EQ,
    "!=": TokenType.NOT_EQ,
    "<=": TokenType.LTE,
    ">=": TokenType.GTE,
    "+=": TokenType.PLUS_EQ,
    "-=": TokenType.MINUS_EQ,
    "*=": TokenType.STAR_EQ,
    "/=": TokenType.SLASH_EQ,
    "%=": TokenType.PERCENT_EQ,
}

_ONE_CHAR_OPS = {
    "+": TokenType.PLUS,
    "-": TokenType.MINUS,
    "*": TokenType.STAR,
    "/": TokenType.SLASH,
    "%": TokenType.PERCENT,
    "=": TokenType.EQ,
    "<": TokenType.LT,
    ">": TokenType.GT,
    "|": TokenType.PIPE,
    "(": TokenType.LPAREN,
    ")": TokenType.RPAREN,
    "[": TokenType.LBRACKET,
    "]": TokenType.RBRACKET,
    "{": TokenType.LBRACE,
    "}": TokenType.RBRACE,
    ",": TokenType.COMMA,
    ":": TokenType.COLON,
    ".": TokenType.DOT,
}


class Lexer:
    """Tokenizes AchillesPY source code with Python-style INDENT/DEDENT tokens."""

    def __init__(self, source: str, filename: str = "<stdin>", line_offset: int = 0) -> None:
        self.source = source.replace("\r\n", "\n").replace("\r", "\n")
        self.filename = filename
        self.pos = 0
        self.line = 1 + line_offset
        self.col = 1
        self.indent_stack: list[int] = [0]
        self.bracket_depth = 0
        self.at_line_start = True
        self.tokens: list[Token] = []

    def _peek(self, offset: int = 0) -> str:
        idx = self.pos + offset
        if idx >= len(self.source):
            return ""
        return self.source[idx]

    def _advance(self) -> str:
        ch = self.source[self.pos]
        self.pos += 1
        if ch == "\n":
            self.line += 1
            self.col = 1
        else:
            self.col += 1
        return ch

    def _error(self, msg: str, line: int | None = None, col: int | None = None) -> LexError:
        return LexError(msg, line=line or self.line, col=col or self.col, filename=self.filename)

    def tokenize(self) -> list[Token]:
        n = len(self.source)
        while self.pos < n:
            if self.at_line_start:
                self._handle_line_start()
                if self.pos >= n:
                    break

            ch = self._peek()

            # Horizontal whitespace
            if ch in (" ", "\t"):
                self._advance()
                continue

            # Backslash line continuation
            if ch == "\\" and self._peek(1) == "\n":
                self._advance()
                self._advance()
                continue

            # Comment
            if ch == "#":
                while self.pos < n and self._peek() != "\n":
                    self._advance()
                continue

            # Newline
            if ch == "\n":
                line, col = self.line, self.col
                self._advance()
                if self.bracket_depth == 0:
                    if self.tokens and self.tokens[-1].type not in (
                        TokenType.NEWLINE,
                        TokenType.INDENT,
                        TokenType.DEDENT,
                    ):
                        self.tokens.append(Token(TokenType.NEWLINE, "\n", line, col))
                    self.at_line_start = True
                continue

            # Strings
            if ch in ('"', "'"):
                self._lex_string()
                continue

            # Numbers
            if ch.isdigit():
                self._lex_number()
                continue

            # Identifiers & Keywords
            if ch.isalpha() or ch == "_":
                self._lex_ident()
                continue

            # Two-char operators
            two = self.source[self.pos : self.pos + 2]
            if two in _TWO_CHAR_OPS:
                line, col = self.line, self.col
                self._advance()
                self._advance()
                self.tokens.append(Token(_TWO_CHAR_OPS[two], two, line, col))
                continue

            # One-char operators & brackets
            if ch in _ONE_CHAR_OPS:
                line, col = self.line, self.col
                self._advance()
                if ch in ("(", "[", "{"):
                    self.bracket_depth += 1
                elif ch in (")", "]", "}"):
                    if self.bracket_depth > 0:
                        self.bracket_depth -= 1
                self.tokens.append(Token(_ONE_CHAR_OPS[ch], ch, line, col))
                continue

            raise self._error(f"Unexpected character {ch!r}")

        # Ensure trailing newline before closing indents
        if self.tokens and self.tokens[-1].type not in (
            TokenType.NEWLINE,
            TokenType.INDENT,
            TokenType.DEDENT,
        ):
            self.tokens.append(Token(TokenType.NEWLINE, "\n", self.line, self.col))

        while len(self.indent_stack) > 1:
            self.indent_stack.pop()
            self.tokens.append(Token(TokenType.DEDENT, "", self.line, self.col))

        self.tokens.append(Token(TokenType.EOF, None, self.line, self.col))
        return self.tokens

    def _handle_line_start(self) -> None:
        self.at_line_start = False
        n = len(self.source)
        while self.pos < n:
            indent = 0
            start_pos = self.pos
            while self.pos < n and self._peek() in (" ", "\t"):
                c = self._advance()
                indent += 4 if c == "\t" else 1

            # Skip blank lines and comment-only lines
            if self.pos >= n:
                return
            if self._peek() == "\n":
                self._advance()
                continue
            if self._peek() == "#":
                while self.pos < n and self._peek() != "\n":
                    self._advance()
                if self.pos < n and self._peek() == "\n":
                    self._advance()
                continue

            # Meaningful line at this indentation level
            if self.bracket_depth > 0:
                return

            cur = self.indent_stack[-1]
            if indent > cur:
                self.indent_stack.append(indent)
                self.tokens.append(Token(TokenType.INDENT, indent, self.line, 1))
            elif indent < cur:
                while len(self.indent_stack) > 1 and self.indent_stack[-1] > indent:
                    self.indent_stack.pop()
                    self.tokens.append(Token(TokenType.DEDENT, indent, self.line, 1))
                if self.indent_stack[-1] != indent:
                    raise self._error(
                        f"Inconsistent dedent (got {indent} spaces, expected {self.indent_stack[-1]})",
                        line=self.line,
                        col=1,
                    )
            return

    def _lex_number(self) -> None:
        line, col = self.line, self.col
        start = self.pos
        is_float = False
        while self._peek().isdigit() or self._peek() == "_":
            self._advance()
        if self._peek() == "." and self._peek(1).isdigit():
            is_float = True
            self._advance()
            while self._peek().isdigit() or self._peek() == "_":
                self._advance()
        if self._peek() in ("e", "E"):
            is_float = True
            self._advance()
            if self._peek() in ("+", "-"):
                self._advance()
            if not self._peek().isdigit():
                raise self._error("Invalid exponent in numeric literal", line, col)
            while self._peek().isdigit() or self._peek() == "_":
                self._advance()
        raw = self.source[start : self.pos].replace("_", "")
        if is_float:
            self.tokens.append(Token(TokenType.FLOAT, float(raw), line, col))
        else:
            self.tokens.append(Token(TokenType.INT, int(raw), line, col))

    def _lex_ident(self) -> None:
        line, col = self.line, self.col
        start = self.pos
        while self._peek().isalnum() or self._peek() == "_":
            self._advance()
        text = self.source[start : self.pos]
        tok_type = KEYWORDS.get(text, TokenType.IDENT)
        val: Any = text
        if tok_type == TokenType.TRUE:
            val = True
        elif tok_type == TokenType.FALSE:
            val = False
        elif tok_type == TokenType.NONE:
            val = None
        self.tokens.append(Token(tok_type, val, line, col))

    def _lex_string(self) -> None:
        line, col = self.line, self.col
        quote = self._advance()
        triple = False
        if self._peek() == quote and self._peek(1) == quote:
            triple = True
            self._advance()
            self._advance()

        allow_interp = quote == '"'
        parts: list[tuple[Any, ...]] = []
        buf: list[str] = []
        has_interp = False

        while self.pos < len(self.source):
            ch = self._peek()
            if not triple and ch == "\n":
                raise self._error("Unterminated string literal", line, col)

            if triple and ch == quote and self._peek(1) == quote and self._peek(2) == quote:
                self._advance()
                self._advance()
                self._advance()
                break
            if not triple and ch == quote:
                self._advance()
                break

            if ch == "\\":
                self._advance()
                if self.pos >= len(self.source):
                    raise self._error("Unterminated escape sequence", line, col)
                esc = self._advance()
                buf.append(_ESCAPES.get(esc, "\\" + esc))
                continue

            if allow_interp and ch == "{":
                if self._peek(1) == "{":
                    self._advance()
                    self._advance()
                    buf.append("{")
                    continue
                if buf:
                    parts.append(("str", "".join(buf)))
                    buf.clear()
                has_interp = True
                self._advance()  # consume '{'
                expr_line, expr_col = self.line, self.col
                expr_src = self._read_interp_expr(expr_line, expr_col)
                parts.append(("expr", expr_src, expr_line, expr_col))
                continue

            if allow_interp and ch == "}" and self._peek(1) == "}":
                self._advance()
                self._advance()
                buf.append("}")
                continue

            buf.append(self._advance())
        else:
            raise self._error("Unterminated string literal", line, col)

        if has_interp:
            if buf:
                parts.append(("str", "".join(buf)))
            self.tokens.append(Token(TokenType.INTERP_STRING, parts, line, col))
        else:
            self.tokens.append(Token(TokenType.STRING, "".join(buf), line, col))

    def _read_interp_expr(self, start_line: int, start_col: int) -> str:
        """Read characters inside `{ ... }` up to matching `}`."""
        depth = 1
        chars: list[str] = []
        in_quote: str | None = None
        while self.pos < len(self.source):
            ch = self._advance()
            if in_quote is not None:
                chars.append(ch)
                if ch == "\\" and self.pos < len(self.source):
                    chars.append(self._advance())
                elif ch == in_quote:
                    in_quote = None
                continue
            if ch in ('"', "'"):
                in_quote = ch
                chars.append(ch)
                continue
            if ch == "{":
                depth += 1
                chars.append(ch)
                continue
            if ch == "}":
                depth -= 1
                if depth == 0:
                    expr = "".join(chars).strip()
                    if not expr:
                        raise self._error("Empty interpolation expression '{}'", start_line, start_col)
                    return expr
                chars.append(ch)
                continue
            chars.append(ch)
        raise self._error("Unterminated '{' in interpolated string", start_line, start_col)
