"""AST node definitions for AchillesPY."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Node:
    line: int = 0
    col: int = 0


@dataclass
class Program(Node):
    statements: list[Stmt] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------

class Stmt(Node):
    pass


@dataclass
class ExprStmt(Stmt):
    expr: Expr = field(default_factory=lambda: LiteralExpr(value=None))


@dataclass
class VarDeclStmt(Stmt):
    name: str = ""
    value: Expr = field(default_factory=lambda: LiteralExpr(value=None))
    is_const: bool = False
    is_let: bool = False
    type_ann: str | None = None


@dataclass
class AssignStmt(Stmt):
    target: Expr = field(default_factory=lambda: IdentExpr(name=""))
    op: str = "="  # "=", "+=", "-=", "*=", "/=", "%="
    value: Expr = field(default_factory=lambda: LiteralExpr(value=None))


@dataclass
class Param:
    name: str
    type_ann: str | None = None
    default: Expr | None = None


@dataclass
class FuncDefStmt(Stmt):
    name: str = ""
    params: list[Param] = field(default_factory=list)
    return_type: str | None = None
    body: list[Stmt] = field(default_factory=list)


@dataclass
class StructField:
    name: str
    type_ann: str | None = None
    default: Expr | None = None
    line: int = 0


@dataclass
class StructDefStmt(Stmt):
    name: str = ""
    fields: list[StructField] = field(default_factory=list)
    methods: list[FuncDefStmt] = field(default_factory=list)


@dataclass
class IfBranch:
    condition: Expr
    body: list[Stmt]
    line: int = 0


@dataclass
class IfStmt(Stmt):
    branches: list[IfBranch] = field(default_factory=list)
    else_body: list[Stmt] = field(default_factory=list)


@dataclass
class WhileStmt(Stmt):
    condition: Expr = field(default_factory=lambda: LiteralExpr(value=False))
    body: list[Stmt] = field(default_factory=list)


@dataclass
class ForStmt(Stmt):
    targets: list[str] = field(default_factory=list)
    iterable: Expr = field(default_factory=lambda: ListExpr(elements=[]))
    body: list[Stmt] = field(default_factory=list)


@dataclass
class ReturnStmt(Stmt):
    value: Expr | None = None


@dataclass
class BreakStmt(Stmt):
    pass


@dataclass
class ContinueStmt(Stmt):
    pass


@dataclass
class PassStmt(Stmt):
    pass


@dataclass
class AssertStmt(Stmt):
    condition: Expr = field(default_factory=lambda: LiteralExpr(value=True))
    message: Expr | None = None


@dataclass
class TryCatchStmt(Stmt):
    try_body: list[Stmt] = field(default_factory=list)
    catch_var: str | None = None
    catch_body: list[Stmt] = field(default_factory=list)
    finally_body: list[Stmt] = field(default_factory=list)


@dataclass
class ThrowStmt(Stmt):
    value: Expr = field(default_factory=lambda: LiteralExpr(value=""))


# ---------------------------------------------------------------------------
# Pattern Matching
# ---------------------------------------------------------------------------

class Pattern(Node):
    pass


@dataclass
class WildcardPattern(Pattern):
    pass


@dataclass
class LiteralPattern(Pattern):
    value: Any = None


@dataclass
class VarPattern(Pattern):
    name: str = ""


@dataclass
class OrPattern(Pattern):
    patterns: list[Pattern] = field(default_factory=list)


@dataclass
class ListPattern(Pattern):
    elements: list[Pattern] = field(default_factory=list)
    rest_name: str | None = None


@dataclass
class StructPattern(Pattern):
    struct_name: str = ""
    positional: list[Pattern] = field(default_factory=list)
    keyword: list[tuple[str, Pattern]] = field(default_factory=list)


@dataclass
class MatchCase:
    pattern: Pattern
    guard: Expr | None = None
    body: list[Stmt] = field(default_factory=list)
    line: int = 0


@dataclass
class MatchStmt(Stmt):
    subject: Expr = field(default_factory=lambda: LiteralExpr(value=None))
    cases: list[MatchCase] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------

class Expr(Node):
    pass


@dataclass
class LiteralExpr(Expr):
    value: Any = None


@dataclass
class InterpStringExpr(Expr):
    # Each part is either a raw string (str) or an Expr
    parts: list[str | Expr] = field(default_factory=list)


@dataclass
class IdentExpr(Expr):
    name: str = ""


@dataclass
class ListExpr(Expr):
    elements: list[Expr] = field(default_factory=list)


@dataclass
class DictExpr(Expr):
    entries: list[tuple[Expr, Expr]] = field(default_factory=list)


@dataclass
class UnaryExpr(Expr):
    op: str = ""
    operand: Expr = field(default_factory=lambda: LiteralExpr(value=None))


@dataclass
class BinaryExpr(Expr):
    op: str = ""
    left: Expr = field(default_factory=lambda: LiteralExpr(value=None))
    right: Expr = field(default_factory=lambda: LiteralExpr(value=None))


@dataclass
class PipeExpr(Expr):
    left: Expr = field(default_factory=lambda: LiteralExpr(value=None))
    right: Expr = field(default_factory=lambda: LiteralExpr(value=None))


@dataclass
class CallExpr(Expr):
    callee: Expr = field(default_factory=lambda: IdentExpr(name=""))
    args: list[Expr] = field(default_factory=list)
    kwargs: list[tuple[str, Expr]] = field(default_factory=list)


@dataclass
class IndexExpr(Expr):
    obj: Expr = field(default_factory=lambda: IdentExpr(name=""))
    index: Expr = field(default_factory=lambda: LiteralExpr(value=0))


@dataclass
class SliceExpr(Expr):
    obj: Expr = field(default_factory=lambda: IdentExpr(name=""))
    start: Expr | None = None
    stop: Expr | None = None
    step: Expr | None = None


@dataclass
class AttrExpr(Expr):
    obj: Expr = field(default_factory=lambda: IdentExpr(name=""))
    attr: str = ""


@dataclass
class LambdaExpr(Expr):
    params: list[Param] = field(default_factory=list)
    return_type: str | None = None
    body: Expr = field(default_factory=lambda: LiteralExpr(value=None))
