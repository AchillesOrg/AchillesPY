"""Token definitions for AchillesPY."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto
from typing import Any


class TokenType(Enum):
    # Literals & Identifiers
    INT = auto()
    FLOAT = auto()
    STRING = auto()
    INTERP_STRING = auto()
    IDENT = auto()

    # Keywords
    DEF = auto()
    FN = auto()
    CONST = auto()
    LET = auto()
    STRUCT = auto()
    MATCH = auto()
    CASE = auto()
    IF = auto()
    ELIF = auto()
    ELSE = auto()
    WHILE = auto()
    FOR = auto()
    IN = auto()
    RETURN = auto()
    BREAK = auto()
    CONTINUE = auto()
    PASS = auto()
    TRY = auto()
    CATCH = auto()
    FINALLY = auto()
    THROW = auto()
    AND = auto()
    OR = auto()
    NOT = auto()
    TRUE = auto()
    FALSE = auto()
    NONE = auto()
    ASSERT = auto()

    # Operators & Punctuation
    PLUS = auto()         # +
    MINUS = auto()        # -
    STAR = auto()         # *
    SLASH = auto()        # /
    FLOOR_DIV = auto()    # //
    PERCENT = auto()      # %
    POWER = auto()        # **

    EQ = auto()           # =
    PLUS_EQ = auto()      # +=
    MINUS_EQ = auto()     # -=
    STAR_EQ = auto()      # *=
    SLASH_EQ = auto()     # /=
    PERCENT_EQ = auto()   # %=

    EQ_EQ = auto()        # ==
    NOT_EQ = auto()       # !=
    LT = auto()           # <
    LTE = auto()          # <=
    GT = auto()           # >
    GTE = auto()          # >=

    PIPE_GT = auto()      # |>
    PIPE = auto()         # |
    ARROW = auto()        # ->
    FAT_ARROW = auto()    # =>

    LPAREN = auto()       # (
    RPAREN = auto()       # )
    LBRACKET = auto()     # [
    RBRACKET = auto()     # ]
    LBRACE = auto()       # {
    RBRACE = auto()       # }
    COMMA = auto()        # ,
    COLON = auto()        # :
    DOT = auto()          # .

    # Indentation & Structure
    NEWLINE = auto()
    INDENT = auto()
    DEDENT = auto()
    EOF = auto()


KEYWORDS: dict[str, TokenType] = {
    "def": TokenType.DEF,
    "fn": TokenType.FN,
    "const": TokenType.CONST,
    "let": TokenType.LET,
    "struct": TokenType.STRUCT,
    "match": TokenType.MATCH,
    "case": TokenType.CASE,
    "if": TokenType.IF,
    "elif": TokenType.ELIF,
    "else": TokenType.ELSE,
    "while": TokenType.WHILE,
    "for": TokenType.FOR,
    "in": TokenType.IN,
    "return": TokenType.RETURN,
    "break": TokenType.BREAK,
    "continue": TokenType.CONTINUE,
    "pass": TokenType.PASS,
    "try": TokenType.TRY,
    "catch": TokenType.CATCH,
    "finally": TokenType.FINALLY,
    "throw": TokenType.THROW,
    "raise": TokenType.THROW,
    "and": TokenType.AND,
    "or": TokenType.OR,
    "not": TokenType.NOT,
    "True": TokenType.TRUE,
    "False": TokenType.FALSE,
    "None": TokenType.NONE,
    "assert": TokenType.ASSERT,
}


@dataclass(frozen=True)
class Token:
    type: TokenType
    value: Any
    line: int
    col: int

    def __repr__(self) -> str:
        return f"Token({self.type.name}, {self.value!r}, {self.line}:{self.col})"
