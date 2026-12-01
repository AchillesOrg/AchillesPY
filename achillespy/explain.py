"""Deterministic offline Explain Mode for AchillesPY.

Walks the parsed AST to produce a line-by-line explanation of control flow,
inferred/annotated types, pipe operator stages, pattern matching, and
memory/allocation behavior (stack scalars vs heap objects).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import ast_nodes as ast
from .parser import parse_source


_SCALAR_TYPES = {"int", "float", "bool", "None"}
_HEAP_TYPES = {"str", "list", "dict", "fn"}


@dataclass
class _ExplainStats:
    functions: int = 0
    structs: int = 0
    pipelines: int = 0
    matches: int = 0
    consts: int = 0
    heap_allocs: int = 0
    stack_scalars: int = 0
    recursive_fns: list[str] = field(default_factory=list)


class Explainer:
    """Offline AST-driven code explainer."""

    def __init__(self, filename: str = "<stdin>") -> None:
        self.filename = filename
        self.lines: list[str] = []
        self.env_types: dict[str, str] = {
            "math": "module",
        }
        self.fn_returns: dict[str, str] = {
            "len": "int",
            "range": "list[int]",
            "sum": "number",
            "min": "number",
            "max": "number",
            "abs": "number",
            "round": "int",
            "str": "str",
            "int": "int",
            "float": "float",
            "bool": "bool",
            "type": "str",
            "map": "list",
            "filter": "list",
            "sorted": "list",
            "reversed": "list",
            "take": "list",
            "drop": "list",
            "join": "str",
            "keys": "list",
            "values": "list",
            "items": "list",
            "print": "None",
        }
        self.structs: dict[str, list[ast.StructField]] = {}
        self.stats = _ExplainStats()

    def explain(self, program: ast.Program) -> str:
        self.lines = [
            f"=== AchillesPY Explain Mode: {self.filename} ===",
            "",
        ]
        # Pre-register top-level structs & function return types for forward references
        for stmt in program.statements:
            if isinstance(stmt, ast.StructDefStmt):
                self.structs[stmt.name] = stmt.fields
            elif isinstance(stmt, ast.FuncDefStmt):
                if stmt.return_type:
                    self.fn_returns[stmt.name] = stmt.return_type

        for stmt in program.statements:
            self._explain_stmt(stmt, indent=0)

        self.lines.append("")
        self.lines.append("=== Summary ===")
        self.lines.append(
            f"  Declarations : {self.stats.functions} function(s), "
            f"{self.stats.structs} struct(s), {self.stats.consts} const binding(s)"
        )
        self.lines.append(
            f"  Control flow : {self.stats.pipelines} pipeline(s), {self.stats.matches} match block(s)"
        )
        self.lines.append(
            f"  Memory model : {self.stats.stack_scalars} stack scalar binding(s), "
            f"{self.stats.heap_allocs} heap allocation site(s)"
        )
        if self.stats.recursive_fns:
            self.lines.append(
                f"  Recursion    : {', '.join(self.stats.recursive_fns)} (grows call stack per depth)"
            )
        return "\n".join(self.lines) + "\n"

    def _emit(self, indent: int, text: str) -> None:
        self.lines.append("  " * indent + text)

    # ------------------------------------------------------------------
    # Type & Allocation Inference
    # ------------------------------------------------------------------

    def _infer_type(self, expr: ast.Expr) -> str:
        if isinstance(expr, ast.LiteralExpr):
            v = expr.value
            if v is None:
                return "None"
            if isinstance(v, bool):
                return "bool"
            if isinstance(v, int):
                return "int"
            if isinstance(v, float):
                return "float"
            if isinstance(v, str):
                return "str"
            return "any"
        if isinstance(expr, ast.InterpStringExpr):
            return "str"
        if isinstance(expr, ast.IdentExpr):
            return self.env_types.get(expr.name, "any")
        if isinstance(expr, ast.ListExpr):
            if expr.elements:
                elem_t = self._infer_type(expr.elements[0])
                return f"list[{elem_t}]"
            return "list"
        if isinstance(expr, ast.DictExpr):
            return "dict"
        if isinstance(expr, ast.LambdaExpr):
            return f"fn -> {expr.return_type or self._infer_type(expr.body)}"
        if isinstance(expr, ast.UnaryExpr):
            if expr.op == "not":
                return "bool"
            return self._infer_type(expr.operand)
        if isinstance(expr, ast.BinaryExpr):
            if expr.op in ("==", "!=", "<", "<=", ">", ">=", "in", "not in"):
                return "bool"
            lt = self._infer_type(expr.left)
            rt = self._infer_type(expr.right)
            if expr.op == "/":
                return "float"
            if "str" in (lt, rt) and expr.op == "+":
                return "str"
            if "float" in (lt, rt):
                return "float"
            if lt == "int" and rt == "int":
                return "int"
            return lt if lt != "any" else rt
        if isinstance(expr, ast.PipeExpr):
            return self._infer_pipe_type(expr)
        if isinstance(expr, ast.CallExpr):
            if isinstance(expr.callee, ast.IdentExpr):
                name = expr.callee.name
                if name in self.structs:
                    return name
                if name in self.fn_returns:
                    return self.fn_returns[name]
            if isinstance(expr.callee, ast.AttrExpr):
                if expr.callee.attr in ("upper", "lower", "strip", "replace", "join"):
                    return "str"
                if expr.callee.attr in ("split", "keys", "values", "items"):
                    return "list"
                if expr.callee.attr in ("sqrt", "sin", "cos", "tan", "log", "exp", "pow"):
                    return "float"
                if expr.callee.attr in ("len", "floor", "ceil", "gcd", "factorial"):
                    return "int"
                if expr.callee.attr in ("startswith", "endswith", "contains"):
                    return "bool"
            return "any"
        if isinstance(expr, ast.AttrExpr):
            obj_t = self._infer_type(expr.obj)
            if obj_t in self.structs:
                for f in self.structs[obj_t]:
                    if f.name == expr.attr and f.type_ann:
                        return f.type_ann
            return "any"
        return "any"

    def _infer_pipe_type(self, expr: ast.PipeExpr) -> str:
        rhs = expr.right
        if isinstance(rhs, ast.CallExpr) and isinstance(rhs.callee, ast.IdentExpr):
            return self.fn_returns.get(rhs.callee.name, "any")
        if isinstance(rhs, ast.IdentExpr):
            return self.fn_returns.get(rhs.name, "any")
        if isinstance(rhs, ast.LambdaExpr):
            return rhs.return_type or self._infer_type(rhs.body)
        return "any"

    def _mem_note(self, typ: str, expr: ast.Expr | None = None) -> str:
        base = typ.split("[", 1)[0]
        if isinstance(expr, ast.InterpStringExpr):
            self.stats.heap_allocs += 1
            return "heap-allocated formatted string buffer"
        if isinstance(expr, ast.ListExpr):
            self.stats.heap_allocs += 1
            return f"heap-allocated dynamic list ({len(expr.elements)} initial item(s))"
        if isinstance(expr, ast.DictExpr):
            self.stats.heap_allocs += 1
            return f"heap-allocated hash map ({len(expr.entries)} initial entry/entries)"
        if isinstance(expr, ast.LambdaExpr):
            self.stats.heap_allocs += 1
            return "closure/function value"
        if base in self.structs:
            self.stats.heap_allocs += 1
            return f"heap-allocated struct '{base}'"
        if base in _HEAP_TYPES:
            self.stats.heap_allocs += 1
            return f"heap-allocated {base}"
        if base in _SCALAR_TYPES or base == "number":
            self.stats.stack_scalars += 1
            return f"stack scalar ({base})"
        return "tagged value (stack scalar or heap ref)"

    def _expr_summary(self, expr: ast.Expr) -> str:
        if isinstance(expr, ast.LiteralExpr):
            return repr(expr.value)
        if isinstance(expr, ast.InterpStringExpr):
            interp_exprs = [self._expr_summary(p) for p in expr.parts if not isinstance(p, str)]
            return f'interpolated string with {{{", ".join(interp_exprs)}}}'
        if isinstance(expr, ast.IdentExpr):
            return expr.name
        if isinstance(expr, ast.ListExpr):
            return f"list[{len(expr.elements)}]"
        if isinstance(expr, ast.DictExpr):
            return f"dict[{len(expr.entries)}]"
        if isinstance(expr, ast.UnaryExpr):
            return f"{expr.op} {self._expr_summary(expr.operand)}"
        if isinstance(expr, ast.BinaryExpr):
            return f"({self._expr_summary(expr.left)} {expr.op} {self._expr_summary(expr.right)})"
        if isinstance(expr, ast.CallExpr):
            args = ", ".join(self._expr_summary(a) for a in expr.args)
            return f"{self._expr_summary(expr.callee)}({args})"
        if isinstance(expr, ast.AttrExpr):
            return f"{self._expr_summary(expr.obj)}.{expr.attr}"
        if isinstance(expr, ast.IndexExpr):
            return f"{self._expr_summary(expr.obj)}[{self._expr_summary(expr.index)}]"
        if isinstance(expr, ast.SliceExpr):
            return f"{self._expr_summary(expr.obj)}[slice]"
        if isinstance(expr, ast.LambdaExpr):
            ps = ", ".join(p.name for p in expr.params)
            return f"fn({ps}) => {self._expr_summary(expr.body)}"
        if isinstance(expr, ast.PipeExpr):
            stages = self._flatten_pipe(expr)
            return " |> ".join(self._expr_summary(s) for s in stages)
        return type(expr).__name__

    def _flatten_pipe(self, expr: ast.PipeExpr) -> list[ast.Expr]:
        stages: list[ast.Expr] = []
        cur: ast.Expr = expr
        while isinstance(cur, ast.PipeExpr):
            stages.append(cur.right)
            cur = cur.left
        stages.append(cur)
        stages.reverse()
        return stages

    def _pattern_summary(self, pat: ast.Pattern) -> str:
        if isinstance(pat, ast.WildcardPattern):
            return "_ (wildcard)"
        if isinstance(pat, ast.LiteralPattern):
            return repr(pat.value)
        if isinstance(pat, ast.VarPattern):
            return f"{pat.name} (binds variable)"
        if isinstance(pat, ast.OrPattern):
            return " | ".join(self._pattern_summary(p) for p in pat.patterns)
        if isinstance(pat, ast.ListPattern):
            parts = [self._pattern_summary(p) for p in pat.elements]
            if pat.rest_name:
                parts.append(f"*{pat.rest_name}")
            return "[" + ", ".join(parts) + "]"
        if isinstance(pat, ast.StructPattern):
            parts = [self._pattern_summary(p) for p in pat.positional]
            parts.extend(f"{k}={self._pattern_summary(p)}" for k, p in pat.keyword)
            return f"{pat.struct_name}({', '.join(parts)})"
        return type(pat).__name__

    def _contains_call_to(self, stmts: list[ast.Stmt], fn_name: str) -> bool:
        def check_expr(e: ast.Expr | None) -> bool:
            if e is None:
                return False
            if isinstance(e, ast.CallExpr):
                if isinstance(e.callee, ast.IdentExpr) and e.callee.name == fn_name:
                    return True
                return check_expr(e.callee) or any(check_expr(a) for a in e.args)
            if isinstance(e, ast.BinaryExpr):
                return check_expr(e.left) or check_expr(e.right)
            if isinstance(e, ast.UnaryExpr):
                return check_expr(e.operand)
            if isinstance(e, ast.PipeExpr):
                return check_expr(e.left) or check_expr(e.right)
            if isinstance(e, ast.InterpStringExpr):
                return any(check_expr(p) for p in e.parts if isinstance(p, ast.Expr))
            if isinstance(e, ast.ListExpr):
                return any(check_expr(x) for x in e.elements)
            if isinstance(e, ast.LambdaExpr):
                return check_expr(e.body)
            return False

        for s in stmts:
            if isinstance(s, ast.ExprStmt) and check_expr(s.expr):
                return True
            if isinstance(s, ast.ReturnStmt) and check_expr(s.value):
                return True
            if isinstance(s, ast.VarDeclStmt) and check_expr(s.value):
                return True
            if isinstance(s, ast.AssignStmt) and check_expr(s.value):
                return True
            if isinstance(s, ast.IfStmt):
                for br in s.branches:
                    if check_expr(br.condition) or self._contains_call_to(br.body, fn_name):
                        return True
                if self._contains_call_to(s.else_body, fn_name):
                    return True
            if isinstance(s, ast.WhileStmt) and (check_expr(s.condition) or self._contains_call_to(s.body, fn_name)):
                return True
            if isinstance(s, ast.ForStmt) and (check_expr(s.iterable) or self._contains_call_to(s.body, fn_name)):
                return True
            if isinstance(s, ast.MatchStmt):
                for c in s.cases:
                    if self._contains_call_to(c.body, fn_name):
                        return True
        return False

    # ------------------------------------------------------------------
    # Statement Explanation
    # ------------------------------------------------------------------

    def _explain_pipeline(self, pipe: ast.PipeExpr, indent: int) -> None:
        self.stats.pipelines += 1
        stages = self._flatten_pipe(pipe)
        self._emit(indent, f"Pipeline ({len(stages)} stages):")
        cur_t = self._infer_type(stages[0])
        self._emit(indent + 1, f"1. Input  : {self._expr_summary(stages[0])}  [type: {cur_t}]")
        for idx, st in enumerate(stages[1:], start=2):
            next_t = self._infer_pipe_type(ast.PipeExpr(left=stages[0], right=st))
            alloc = " -> allocates intermediate list" if next_t.startswith("list") else ""
            self._emit(indent + 1, f"{idx}. Pipe |> {self._expr_summary(st)}  [out: {next_t}{alloc}]")

    def _explain_stmt(self, stmt: ast.Stmt, indent: int) -> None:
        loc = f"[L{stmt.line}]"

        if isinstance(stmt, ast.VarDeclStmt):
            inferred = self._infer_type(stmt.value)
            final_t = stmt.type_ann or inferred
            self.env_types[stmt.name] = final_t
            kind = "const (immutable)" if stmt.is_const else ("let (local mutable)" if stmt.is_let else "typed binding")
            if stmt.is_const:
                self.stats.consts += 1
            mem = self._mem_note(final_t, stmt.value)
            ann_str = f"annotated {stmt.type_ann}" if stmt.type_ann else f"inferred {inferred}"
            self._emit(
                indent,
                f"{loc} Bind `{stmt.name}` ({kind}) = {self._expr_summary(stmt.value)} "
                f"| type: {ann_str} | mem: {mem}",
            )
            if isinstance(stmt.value, ast.PipeExpr):
                self._explain_pipeline(stmt.value, indent + 1)
            return

        if isinstance(stmt, ast.AssignStmt):
            t = self._infer_type(stmt.value)
            if isinstance(stmt.target, ast.IdentExpr):
                self.env_types[stmt.target.name] = t
            mem = self._mem_note(t, stmt.value)
            self._emit(
                indent,
                f"{loc} Assign `{self._expr_summary(stmt.target)}` {stmt.op} {self._expr_summary(stmt.value)} "
                f"| type: {t} | mem: {mem}",
            )
            if isinstance(stmt.value, ast.PipeExpr):
                self._explain_pipeline(stmt.value, indent + 1)
            return

        if isinstance(stmt, ast.FuncDefStmt):
            self.stats.functions += 1
            params_desc = ", ".join(
                f"{p.name}: {p.type_ann or 'any'}" + (f" = {self._expr_summary(p.default)}" if p.default else "")
                for p in stmt.params
            )
            ret = stmt.return_type or "inferred"
            is_rec = self._contains_call_to(stmt.body, stmt.name)
            if is_rec:
                self.stats.recursive_fns.append(stmt.name)
            rec_note = " | recursive (per-call stack frame)" if is_rec else " | stack frame on call"
            self._emit(indent, f"{loc} Define function `{stmt.name}({params_desc}) -> {ret}`{rec_note}")
            saved_types = dict(self.env_types)
            for p in stmt.params:
                self.env_types[p.name] = p.type_ann or "any"
            for sub in stmt.body:
                self._explain_stmt(sub, indent + 1)
            self.env_types = saved_types
            return

        if isinstance(stmt, ast.StructDefStmt):
            self.stats.structs += 1
            self.structs[stmt.name] = stmt.fields
            f_desc = ", ".join(f"{f.name}: {f.type_ann or 'any'}" for f in stmt.fields)
            self._emit(
                indent,
                f"{loc} Define struct `{stmt.name}` ({len(stmt.fields)} fields: {f_desc}) "
                f"| mem: heap-allocated record with auto-constructor & pretty-printer",
            )
            for m in stmt.methods:
                self._explain_stmt(m, indent + 1)
            return

        if isinstance(stmt, ast.IfStmt):
            for idx, br in enumerate(stmt.branches):
                kw = "If" if idx == 0 else "Elif"
                self._emit(indent, f"[L{br.line}] {kw} {self._expr_summary(br.condition)}:")
                for sub in br.body:
                    self._explain_stmt(sub, indent + 1)
            if stmt.else_body:
                self._emit(indent, "Else:")
                for sub in stmt.else_body:
                    self._explain_stmt(sub, indent + 1)
            return

        if isinstance(stmt, ast.WhileStmt):
            self._emit(indent, f"{loc} While loop while {self._expr_summary(stmt.condition)}:")
            for sub in stmt.body:
                self._explain_stmt(sub, indent + 1)
            return

        if isinstance(stmt, ast.ForStmt):
            it_t = self._infer_type(stmt.iterable)
            targets = ", ".join(stmt.targets)
            self._emit(indent, f"{loc} For `{targets}` in {self._expr_summary(stmt.iterable)} (iterable type: {it_t}):")
            for sub in stmt.body:
                self._explain_stmt(sub, indent + 1)
            return

        if isinstance(stmt, ast.MatchStmt):
            self.stats.matches += 1
            subj_t = self._infer_type(stmt.subject)
            self._emit(
                indent,
                f"{loc} Match `{self._expr_summary(stmt.subject)}` (type: {subj_t}) across {len(stmt.cases)} case(s):",
            )
            for c in stmt.cases:
                g = f" if {self._expr_summary(c.guard)}" if c.guard else ""
                self._emit(indent + 1, f"[L{c.line}] Case {self._pattern_summary(c.pattern)}{g}:")
                for sub in c.body:
                    self._explain_stmt(sub, indent + 2)
            return

        if isinstance(stmt, ast.TryCatchStmt):
            self._emit(indent, f"{loc} Try block (guarded exception scope):")
            for sub in stmt.try_body:
                self._explain_stmt(sub, indent + 1)
            if stmt.catch_body:
                cv = f" as `{stmt.catch_var}`" if stmt.catch_var else ""
                self._emit(indent, f"Catch error{cv}:")
                for sub in stmt.catch_body:
                    self._explain_stmt(sub, indent + 1)
            if stmt.finally_body:
                self._emit(indent, "Finally:")
                for sub in stmt.finally_body:
                    self._explain_stmt(sub, indent + 1)
            return

        if isinstance(stmt, ast.ThrowStmt):
            self._emit(indent, f"{loc} Throw exception {self._expr_summary(stmt.value)}")
            return

        if isinstance(stmt, ast.ReturnStmt):
            if stmt.value is not None:
                t = self._infer_type(stmt.value)
                self._emit(indent, f"{loc} Return {self._expr_summary(stmt.value)} [type: {t}]")
            else:
                self._emit(indent, f"{loc} Return None")
            return

        if isinstance(stmt, ast.BreakStmt):
            self._emit(indent, f"{loc} Break out of enclosing loop")
            return

        if isinstance(stmt, ast.ContinueStmt):
            self._emit(indent, f"{loc} Continue to next loop iteration")
            return

        if isinstance(stmt, ast.PassStmt):
            self._emit(indent, f"{loc} Pass (no-op)")
            return

        if isinstance(stmt, ast.AssertStmt):
            self._emit(indent, f"{loc} Assert {self._expr_summary(stmt.condition)}")
            return

        if isinstance(stmt, ast.ExprStmt):
            t = self._infer_type(stmt.expr)
            if isinstance(stmt.expr, ast.PipeExpr):
                self._emit(indent, f"{loc} Evaluate pipeline [result type: {t}]")
                self._explain_pipeline(stmt.expr, indent + 1)
            else:
                mem = self._mem_note(t, stmt.expr)
                self._emit(indent, f"{loc} Evaluate {self._expr_summary(stmt.expr)} | type: {t} | mem: {mem}")
            return


def explain_source(source: str, filename: str = "<stdin>") -> str:
    """Parse source and return a deterministic offline explanation."""
    program = parse_source(source, filename=filename)
    return Explainer(filename=filename).explain(program)
