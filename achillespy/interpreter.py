"""Tree-walking interpreter for AchillesPY."""

from __future__ import annotations

import math as pymath
import sys
from dataclasses import dataclass
from typing import Any, Callable, TextIO

from . import ast_nodes as ast
from .errors import AchillesError, RuntimeError_, TypeCheckError
from .parser import parse_source


# ---------------------------------------------------------------------------
# Control-flow signals
# ---------------------------------------------------------------------------

class _ReturnSignal(Exception):
    def __init__(self, value: Any) -> None:
        self.value = value


class _BreakSignal(Exception):
    pass


class _ContinueSignal(Exception):
    pass


class _ThrownException(Exception):
    def __init__(self, value: Any) -> None:
        self.value = value
        super().__init__(str(value))


# ---------------------------------------------------------------------------
# Runtime objects
# ---------------------------------------------------------------------------

class Environment:
    """Lexically scoped variable environment with const/let support."""

    def __init__(self, parent: Environment | None = None) -> None:
        self.parent = parent
        self.values: dict[str, Any] = {}
        self.consts: set[str] = set()

    def define(self, name: str, value: Any, is_const: bool = False, line: int | None = None, filename: str = "<stdin>") -> None:
        if name in self.consts:
            raise RuntimeError_(f"Cannot reassign constant '{name}'", line=line, filename=filename)
        self.values[name] = value
        if is_const:
            self.consts.add(name)

    def assign(self, name: str, value: Any, line: int | None = None, filename: str = "<stdin>") -> None:
        env: Environment | None = self
        while env is not None:
            if name in env.values:
                if name in env.consts:
                    raise RuntimeError_(f"Cannot reassign constant '{name}'", line=line, filename=filename)
                env.values[name] = value
                return
            env = env.parent
        # Not found in any enclosing scope -> bind in current scope
        self.values[name] = value

    def get(self, name: str, line: int | None = None, filename: str = "<stdin>") -> Any:
        env: Environment | None = self
        while env is not None:
            if name in env.values:
                return env.values[name]
            env = env.parent
        raise RuntimeError_(f"Undefined variable '{name}'", line=line, filename=filename)


@dataclass
class AchillesFunction:
    name: str
    params: list[ast.Param]
    return_type: str | None
    body: list[ast.Stmt] | ast.Expr
    closure: Environment
    is_lambda: bool = False

    def __repr__(self) -> str:
        return f"<fn {self.name}>"


@dataclass
class StructType:
    name: str
    fields: list[ast.StructField]
    methods: dict[str, AchillesFunction]

    def __repr__(self) -> str:
        return f"<struct {self.name}>"


class StructInstance:
    def __init__(self, struct_type: StructType, data: dict[str, Any]) -> None:
        self._struct_type = struct_type
        self._data = data

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, StructInstance):
            return False
        return self._struct_type.name == other._struct_type.name and self._data == other._data

    def __repr__(self) -> str:
        inner = ", ".join(f"{k}={format_value(v, repr_str=True)}" for k, v in self._data.items())
        return f"{self._struct_type.name}({inner})"


class BoundMethod:
    def __init__(self, instance: Any, fn: Callable[..., Any]) -> None:
        self.instance = instance
        self.fn = fn

    def __repr__(self) -> str:
        return "<bound method>"


class Namespace:
    """Built-in module namespace (e.g., `math`)."""

    def __init__(self, name: str, members: dict[str, Any]) -> None:
        self._name = name
        self._members = members

    def __repr__(self) -> str:
        return f"<module {self._name}>"


def format_value(val: Any, repr_str: bool = False) -> str:
    if val is None:
        return "None"
    if isinstance(val, bool):
        return "True" if val else "False"
    if isinstance(val, str):
        return repr(val) if repr_str else val
    if isinstance(val, int):
        return str(val)
    if isinstance(val, float):
        if val.is_integer() and not pymath.isinf(val):
            return f"{val:.1f}"
        return f"{val:g}" if abs(val) >= 1e12 else str(val)
    if isinstance(val, list):
        return "[" + ", ".join(format_value(x, repr_str=True) for x in val) + "]"
    if isinstance(val, dict):
        items = ", ".join(f"{format_value(k, repr_str=True)}: {format_value(v, repr_str=True)}" for k, v in val.items())
        return "{" + items + "}"
    if isinstance(val, StructInstance):
        return repr(val)
    return str(val)


def type_name_of(val: Any) -> str:
    if val is None:
        return "None"
    if isinstance(val, bool):
        return "bool"
    if isinstance(val, int):
        return "int"
    if isinstance(val, float):
        return "float"
    if isinstance(val, str):
        return "str"
    if isinstance(val, list):
        return "list"
    if isinstance(val, dict):
        return "dict"
    if isinstance(val, StructInstance):
        return val._struct_type.name
    if isinstance(val, StructType):
        return "struct"
    if isinstance(val, (AchillesFunction, BoundMethod)) or callable(val):
        return "fn"
    if isinstance(val, Namespace):
        return "module"
    return type(val).__name__


# ---------------------------------------------------------------------------
# Interpreter
# ---------------------------------------------------------------------------

class Interpreter:
    """Evaluates AchillesPY AST nodes."""

    def __init__(self, stdout: TextIO | None = None, filename: str = "<stdin>") -> None:
        self.stdout: TextIO = stdout if stdout is not None else sys.stdout
        self.filename = filename
        self.globals = Environment()
        self._install_builtins()

    def _install_builtins(self) -> None:
        def apy_print(*args: Any) -> None:
            self.stdout.write(" ".join(format_value(a) for a in args) + "\n")

        def apy_len(x: Any) -> int:
            return len(x)

        def apy_range(*args: Any) -> list[int]:
            return list(range(*[int(a) for a in args]))

        def apy_map(fn: Any, iterable: Any) -> list[Any]:
            return [self._call(fn, [item], {}) for item in iterable]

        def apy_filter(fn: Any, iterable: Any) -> list[Any]:
            return [item for item in iterable if self._is_truthy(self._call(fn, [item], {}))]

        def apy_reduce(*args: Any) -> Any:
            if len(args) == 2:
                fn, iterable = args
                it = iter(iterable)
                try:
                    acc = next(it)
                except StopIteration:
                    raise RuntimeError_("reduce() of empty sequence with no initial value", filename=self.filename)
                for item in it:
                    acc = self._call(fn, [acc, item], {})
                return acc
            if len(args) == 3:
                fn, init, iterable = args
                acc = init
                for item in iterable:
                    acc = self._call(fn, [acc, item], {})
                return acc
            raise RuntimeError_("reduce() expects 2 or 3 arguments", filename=self.filename)

        def apy_take(n: int, iterable: Any) -> list[Any]:
            return list(iterable)[: int(n)]

        def apy_drop(n: int, iterable: Any) -> list[Any]:
            return list(iterable)[int(n) :]

        def apy_flat_map(fn: Any, iterable: Any) -> list[Any]:
            out: list[Any] = []
            for item in iterable:
                res = self._call(fn, [item], {})
                if isinstance(res, list):
                    out.extend(res)
                else:
                    out.append(res)
            return out

        def apy_join(sep: str, iterable: Any) -> str:
            return str(sep).join(format_value(x) for x in iterable)

        def apy_sorted(iterable: Any, key: Any = None, reverse: bool = False) -> list[Any]:
            if key is not None:
                return sorted(iterable, key=lambda x: self._call(key, [x], {}), reverse=bool(reverse))
            return sorted(iterable, reverse=bool(reverse))

        def apy_reversed(iterable: Any) -> list[Any]:
            return list(reversed(list(iterable)))

        def apy_enumerate(iterable: Any, start: int = 0) -> list[list[Any]]:
            return [[i, v] for i, v in enumerate(iterable, int(start))]

        def apy_zip(*iterables: Any) -> list[list[Any]]:
            return [list(t) for t in zip(*iterables)]

        def apy_isinstance(val: Any, typ: Any) -> bool:
            if isinstance(typ, StructType):
                return isinstance(val, StructInstance) and val._struct_type.name == typ.name
            if isinstance(typ, str):
                return self._check_type_bool(val, typ)
            return False

        def apy_push(xs: list[Any], item: Any) -> list[Any]:
            xs.append(item)
            return xs

        def apy_pop(xs: list[Any]) -> Any:
            return xs.pop()

        def apy_keys(d: dict[Any, Any]) -> list[Any]:
            return list(d.keys())

        def apy_values(d: dict[Any, Any]) -> list[Any]:
            return list(d.values())

        def apy_items(d: dict[Any, Any]) -> list[list[Any]]:
            return [[k, v] for k, v in d.items()]

        def apy_contains(container: Any, item: Any) -> bool:
            return item in container

        def apy_split(sep: str, text: str | None = None) -> list[str]:
            if text is None:
                return str(sep).split()
            return str(text).split(str(sep))

        def apy_strip(text: str) -> str:
            return str(text).strip()

        def apy_upper(text: str) -> str:
            return str(text).upper()

        def apy_lower(text: str) -> str:
            return str(text).lower()

        def apy_replace(old: str, new: str, text: str) -> str:
            return str(text).replace(str(old), str(new))

        def apy_sum(iterable: Any, start: Any = 0) -> Any:
            return sum(iterable, start)

        def apy_min(*args: Any) -> Any:
            if len(args) == 1 and isinstance(args[0], list):
                return min(args[0])
            return min(*args)

        def apy_max(*args: Any) -> Any:
            if len(args) == 1 and isinstance(args[0], list):
                return max(args[0])
            return max(*args)

        def apy_round(val: Any, ndigits: Any = None) -> Any:
            if ndigits is None:
                return round(val)
            return round(val, int(ndigits))

        math_ns = Namespace(
            "math",
            {
                "pi": pymath.pi,
                "e": pymath.e,
                "tau": pymath.tau,
                "inf": pymath.inf,
                "sqrt": pymath.sqrt,
                "sin": pymath.sin,
                "cos": pymath.cos,
                "tan": pymath.tan,
                "abs": abs,
                "floor": pymath.floor,
                "ceil": pymath.ceil,
                "log": pymath.log,
                "log10": pymath.log10,
                "exp": pymath.exp,
                "pow": pymath.pow,
                "gcd": pymath.gcd,
                "factorial": pymath.factorial,
            },
        )

        builtins: dict[str, Any] = {
            "print": apy_print,
            "input": lambda prompt="": input(str(prompt)),
            "len": apy_len,
            "range": apy_range,
            "map": apy_map,
            "filter": apy_filter,
            "reduce": apy_reduce,
            "take": apy_take,
            "drop": apy_drop,
            "flat_map": apy_flat_map,
            "join": apy_join,
            "sum": apy_sum,
            "min": apy_min,
            "max": apy_max,
            "abs": abs,
            "round": apy_round,
            "str": lambda x="": format_value(x),
            "int": lambda x=0: int(x),
            "float": lambda x=0.0: float(x),
            "bool": lambda x=False: self._is_truthy(x),
            "list": lambda x=(): list(x),
            "dict": lambda: {},
            "type": type_name_of,
            "isinstance": apy_isinstance,
            "sorted": apy_sorted,
            "reversed": apy_reversed,
            "enumerate": apy_enumerate,
            "zip": apy_zip,
            "any": lambda xs: any(self._is_truthy(x) for x in xs),
            "all": lambda xs: all(self._is_truthy(x) for x in xs),
            "push": apy_push,
            "append": apy_push,
            "pop": apy_pop,
            "keys": apy_keys,
            "values": apy_values,
            "items": apy_items,
            "contains": apy_contains,
            "split": apy_split,
            "strip": apy_strip,
            "upper": apy_upper,
            "lower": apy_lower,
            "replace": apy_replace,
            "math": math_ns,
        }
        for k, v in builtins.items():
            self.globals.define(k, v, is_const=False)

    # ------------------------------------------------------------------
    # Public execution API
    # ------------------------------------------------------------------

    def run(self, source: str, filename: str | None = None) -> Any:
        if filename is not None:
            self.filename = filename
        program = parse_source(source, filename=self.filename)
        return self.exec_program(program)

    def exec_program(self, program: ast.Program) -> Any:
        result: Any = None
        try:
            for stmt in program.statements:
                result = self._exec_stmt(stmt, self.globals)
        except _ThrownException as exc:
            raise RuntimeError_(f"Uncaught error: {format_value(exc.value)}", filename=self.filename) from None
        except _ReturnSignal:
            raise RuntimeError_("'return' outside function", filename=self.filename) from None
        except _BreakSignal:
            raise RuntimeError_("'break' outside loop", filename=self.filename) from None
        except _ContinueSignal:
            raise RuntimeError_("'continue' outside loop", filename=self.filename) from None
        return result

    # ------------------------------------------------------------------
    # Type checking helper
    # ------------------------------------------------------------------

    def _check_type_bool(self, val: Any, type_ann: str) -> bool:
        base = type_ann.split("[", 1)[0].strip()
        if base in ("any", "Any"):
            return True
        if base == "None":
            return val is None
        if base == "bool":
            return isinstance(val, bool)
        if base == "int":
            return isinstance(val, int) and not isinstance(val, bool)
        if base == "float":
            return (isinstance(val, (int, float)) and not isinstance(val, bool))
        if base == "str":
            return isinstance(val, str)
        if base == "list":
            return isinstance(val, list)
        if base == "dict":
            return isinstance(val, dict)
        if base == "fn":
            return isinstance(val, (AchillesFunction, BoundMethod)) or callable(val)
        if isinstance(val, StructInstance) and val._struct_type.name == base:
            return True
        return False

    def _assert_type(self, val: Any, type_ann: str | None, context: str, line: int) -> None:
        if type_ann is None:
            return
        if not self._check_type_bool(val, type_ann):
            raise TypeCheckError(
                f"Type mismatch for {context}: expected '{type_ann}', got '{type_name_of(val)}'",
                line=line,
                filename=self.filename,
            )

    # ------------------------------------------------------------------
    # Statements
    # ------------------------------------------------------------------

    def _exec_block(self, stmts: list[ast.Stmt], env: Environment) -> Any:
        res: Any = None
        for stmt in stmts:
            res = self._exec_stmt(stmt, env)
        return res

    def _exec_stmt(self, stmt: ast.Stmt, env: Environment) -> Any:
        if isinstance(stmt, ast.ExprStmt):
            return self._eval_expr(stmt.expr, env)

        if isinstance(stmt, ast.VarDeclStmt):
            val = self._eval_expr(stmt.value, env)
            self._assert_type(val, stmt.type_ann, f"variable '{stmt.name}'", stmt.line)
            if stmt.is_const or stmt.is_let:
                env.define(stmt.name, val, is_const=stmt.is_const, line=stmt.line, filename=self.filename)
            else:
                env.assign(stmt.name, val, line=stmt.line, filename=self.filename)
            return val

        if isinstance(stmt, ast.AssignStmt):
            val = self._eval_expr(stmt.value, env)
            self._assign_target(stmt.target, stmt.op, val, env, stmt.line)
            return val

        if isinstance(stmt, ast.FuncDefStmt):
            fn = AchillesFunction(
                name=stmt.name,
                params=stmt.params,
                return_type=stmt.return_type,
                body=stmt.body,
                closure=env,
                is_lambda=False,
            )
            env.define(stmt.name, fn, is_const=False, line=stmt.line, filename=self.filename)
            return fn

        if isinstance(stmt, ast.StructDefStmt):
            methods: dict[str, AchillesFunction] = {}
            for m in stmt.methods:
                methods[m.name] = AchillesFunction(
                    name=m.name,
                    params=m.params,
                    return_type=m.return_type,
                    body=m.body,
                    closure=env,
                    is_lambda=False,
                )
            st = StructType(name=stmt.name, fields=stmt.fields, methods=methods)
            env.define(stmt.name, st, is_const=False, line=stmt.line, filename=self.filename)
            return st

        if isinstance(stmt, ast.IfStmt):
            for br in stmt.branches:
                if self._is_truthy(self._eval_expr(br.condition, env)):
                    return self._exec_block(br.body, env)
            if stmt.else_body:
                return self._exec_block(stmt.else_body, env)
            return None

        if isinstance(stmt, ast.WhileStmt):
            while self._is_truthy(self._eval_expr(stmt.condition, env)):
                loop_env = Environment(parent=env)
                try:
                    self._exec_block(stmt.body, loop_env)
                except _BreakSignal:
                    break
                except _ContinueSignal:
                    continue
            return None

        if isinstance(stmt, ast.ForStmt):
            iterable = self._eval_expr(stmt.iterable, env)
            if not isinstance(iterable, (list, str, dict)):
                raise RuntimeError_(
                    f"Cannot iterate over value of type '{type_name_of(iterable)}'",
                    line=stmt.line,
                    filename=self.filename,
                )
            for item in iterable:
                loop_env = Environment(parent=env)
                if len(stmt.targets) == 1:
                    loop_env.define(stmt.targets[0], item, line=stmt.line, filename=self.filename)
                else:
                    if not isinstance(item, (list, tuple)) or len(item) != len(stmt.targets):
                        raise RuntimeError_(
                            f"Cannot unpack item into {len(stmt.targets)} targets",
                            line=stmt.line,
                            filename=self.filename,
                        )
                    for tname, tval in zip(stmt.targets, item):
                        loop_env.define(tname, tval, line=stmt.line, filename=self.filename)
                try:
                    self._exec_block(stmt.body, loop_env)
                except _BreakSignal:
                    break
                except _ContinueSignal:
                    continue
            return None

        if isinstance(stmt, ast.ReturnStmt):
            val = self._eval_expr(stmt.value, env) if stmt.value is not None else None
            raise _ReturnSignal(val)

        if isinstance(stmt, ast.BreakStmt):
            raise _BreakSignal()

        if isinstance(stmt, ast.ContinueStmt):
            raise _ContinueSignal()

        if isinstance(stmt, ast.PassStmt):
            return None

        if isinstance(stmt, ast.AssertStmt):
            cond = self._eval_expr(stmt.condition, env)
            if not self._is_truthy(cond):
                msg = format_value(self._eval_expr(stmt.message, env)) if stmt.message else "Assertion failed"
                raise RuntimeError_(msg, line=stmt.line, filename=self.filename)
            return None

        if isinstance(stmt, ast.ThrowStmt):
            val = self._eval_expr(stmt.value, env)
            raise _ThrownException(val)

        if isinstance(stmt, ast.TryCatchStmt):
            try:
                try_env = Environment(parent=env)
                return self._exec_block(stmt.try_body, try_env)
            except (_ThrownException, RuntimeError_) as exc:
                if stmt.catch_body:
                    catch_env = Environment(parent=env)
                    err_val = exc.value if isinstance(exc, _ThrownException) else exc.message
                    if stmt.catch_var:
                        catch_env.define(stmt.catch_var, err_val)
                    return self._exec_block(stmt.catch_body, catch_env)
                raise
            finally:
                if stmt.finally_body:
                    self._exec_block(stmt.finally_body, env)

        if isinstance(stmt, ast.MatchStmt):
            subject = self._eval_expr(stmt.subject, env)
            for case in stmt.cases:
                bindings: dict[str, Any] = {}
                if self._match_pattern(case.pattern, subject, bindings):
                    case_env = Environment(parent=env)
                    for k, v in bindings.items():
                        case_env.define(k, v)
                    if case.guard is not None:
                        if not self._is_truthy(self._eval_expr(case.guard, case_env)):
                            continue
                    return self._exec_block(case.body, case_env)
            return None

        raise RuntimeError_(f"Unsupported statement: {type(stmt).__name__}", line=stmt.line, filename=self.filename)

    def _assign_target(self, target: ast.Expr, op: str, val: Any, env: Environment, line: int) -> None:
        if isinstance(target, ast.IdentExpr):
            if op != "=":
                cur = env.get(target.name, line=line, filename=self.filename)
                val = self._apply_binary_op(op[:-1], cur, val, line)
            env.assign(target.name, val, line=line, filename=self.filename)
            return

        if isinstance(target, ast.AttrExpr):
            obj = self._eval_expr(target.obj, env)
            if not isinstance(obj, StructInstance):
                raise RuntimeError_(
                    f"Cannot set attribute '{target.attr}' on '{type_name_of(obj)}'",
                    line=line,
                    filename=self.filename,
                )
            if target.attr not in obj._data:
                raise RuntimeError_(
                    f"Struct '{obj._struct_type.name}' has no field '{target.attr}'",
                    line=line,
                    filename=self.filename,
                )
            if op != "=":
                val = self._apply_binary_op(op[:-1], obj._data[target.attr], val, line)
            # Validate field type annotation if declared
            for fld in obj._struct_type.fields:
                if fld.name == target.attr:
                    self._assert_type(val, fld.type_ann, f"field '{obj._struct_type.name}.{fld.name}'", line)
                    break
            obj._data[target.attr] = val
            return

        if isinstance(target, ast.IndexExpr):
            obj = self._eval_expr(target.obj, env)
            idx = self._eval_expr(target.index, env)
            if not isinstance(obj, (list, dict)):
                raise RuntimeError_(
                    f"Cannot assign by index on '{type_name_of(obj)}'",
                    line=line,
                    filename=self.filename,
                )
            if op != "=":
                val = self._apply_binary_op(op[:-1], obj[idx], val, line)
            try:
                obj[idx] = val
            except (IndexError, KeyError, TypeError) as exc:
                raise RuntimeError_(str(exc), line=line, filename=self.filename) from None
            return

        raise RuntimeError_("Invalid assignment target", line=line, filename=self.filename)

    # ------------------------------------------------------------------
    # Pattern Matching
    # ------------------------------------------------------------------

    def _match_pattern(self, pattern: ast.Pattern, value: Any, bindings: dict[str, Any]) -> bool:
        if isinstance(pattern, ast.WildcardPattern):
            return True

        if isinstance(pattern, ast.LiteralPattern):
            if isinstance(pattern.value, bool) != isinstance(value, bool):
                return False
            return value == pattern.value

        if isinstance(pattern, ast.VarPattern):
            bindings[pattern.name] = value
            return True

        if isinstance(pattern, ast.OrPattern):
            for sub in pattern.patterns:
                sub_bindings: dict[str, Any] = {}
                if self._match_pattern(sub, value, sub_bindings):
                    bindings.update(sub_bindings)
                    return True
            return False

        if isinstance(pattern, ast.ListPattern):
            if not isinstance(value, list):
                return False
            if pattern.rest_name is None:
                if len(value) != len(pattern.elements):
                    return False
                for p, v in zip(pattern.elements, value):
                    if not self._match_pattern(p, v, bindings):
                        return False
                return True
            else:
                if len(value) < len(pattern.elements):
                    return False
                for p, v in zip(pattern.elements, value[: len(pattern.elements)]):
                    if not self._match_pattern(p, v, bindings):
                        return False
                bindings[pattern.rest_name] = value[len(pattern.elements) :]
                return True

        if isinstance(pattern, ast.StructPattern):
            if not isinstance(value, StructInstance) or value._struct_type.name != pattern.struct_name:
                return False
            field_names = [f.name for f in value._struct_type.fields]
            if len(pattern.positional) > len(field_names):
                return False
            for fname, sub_p in zip(field_names, pattern.positional):
                if not self._match_pattern(sub_p, value._data[fname], bindings):
                    return False
            for fname, sub_p in pattern.keyword:
                if fname not in value._data:
                    return False
                if not self._match_pattern(sub_p, value._data[fname], bindings):
                    return False
            return True

        return False

    # ------------------------------------------------------------------
    # Expressions
    # ------------------------------------------------------------------

    def _eval_expr(self, expr: ast.Expr, env: Environment) -> Any:
        if isinstance(expr, ast.LiteralExpr):
            return expr.value

        if isinstance(expr, ast.InterpStringExpr):
            out: list[str] = []
            for part in expr.parts:
                if isinstance(part, str):
                    out.append(part)
                else:
                    out.append(format_value(self._eval_expr(part, env)))
            return "".join(out)

        if isinstance(expr, ast.IdentExpr):
            return env.get(expr.name, line=expr.line, filename=self.filename)

        if isinstance(expr, ast.ListExpr):
            return [self._eval_expr(el, env) for el in expr.elements]

        if isinstance(expr, ast.DictExpr):
            return {self._eval_expr(k, env): self._eval_expr(v, env) for k, v in expr.entries}

        if isinstance(expr, ast.LambdaExpr):
            return AchillesFunction(
                name="<lambda>",
                params=expr.params,
                return_type=expr.return_type,
                body=expr.body,
                closure=env,
                is_lambda=True,
            )

        if isinstance(expr, ast.UnaryExpr):
            val = self._eval_expr(expr.operand, env)
            if expr.op == "not":
                return not self._is_truthy(val)
            if expr.op == "-":
                return -val
            if expr.op == "+":
                return +val
            raise RuntimeError_(f"Unknown unary operator '{expr.op}'", line=expr.line, filename=self.filename)

        if isinstance(expr, ast.BinaryExpr):
            if expr.op == "and":
                left = self._eval_expr(expr.left, env)
                return self._eval_expr(expr.right, env) if self._is_truthy(left) else left
            if expr.op == "or":
                left = self._eval_expr(expr.left, env)
                return left if self._is_truthy(left) else self._eval_expr(expr.right, env)
            left = self._eval_expr(expr.left, env)
            right = self._eval_expr(expr.right, env)
            return self._apply_binary_op(expr.op, left, right, expr.line)

        if isinstance(expr, ast.PipeExpr):
            lhs_val = self._eval_expr(expr.left, env)
            rhs = expr.right
            if isinstance(rhs, ast.CallExpr):
                callee = self._eval_expr(rhs.callee, env)
                # Check if `_` placeholder is used in args
                has_placeholder = any(isinstance(a, ast.IdentExpr) and a.name == "_" for a in rhs.args)
                args: list[Any] = []
                for a in rhs.args:
                    if isinstance(a, ast.IdentExpr) and a.name == "_":
                        args.append(lhs_val)
                    else:
                        args.append(self._eval_expr(a, env))
                if not has_placeholder:
                    args.append(lhs_val)
                kwargs = {k: self._eval_expr(v, env) for k, v in rhs.kwargs}
                return self._call(callee, args, kwargs, line=expr.line)
            else:
                callee = self._eval_expr(rhs, env)
                return self._call(callee, [lhs_val], {}, line=expr.line)

        if isinstance(expr, ast.CallExpr):
            callee = self._eval_expr(expr.callee, env)
            args = [self._eval_expr(a, env) for a in expr.args]
            kwargs = {k: self._eval_expr(v, env) for k, v in expr.kwargs}
            return self._call(callee, args, kwargs, line=expr.line)

        if isinstance(expr, ast.AttrExpr):
            obj = self._eval_expr(expr.obj, env)
            return self._get_attr(obj, expr.attr, expr.line)

        if isinstance(expr, ast.IndexExpr):
            obj = self._eval_expr(expr.obj, env)
            idx = self._eval_expr(expr.index, env)
            try:
                return obj[idx]
            except (IndexError, KeyError, TypeError) as exc:
                raise RuntimeError_(str(exc), line=expr.line, filename=self.filename) from None

        if isinstance(expr, ast.SliceExpr):
            obj = self._eval_expr(expr.obj, env)
            start = self._eval_expr(expr.start, env) if expr.start is not None else None
            stop = self._eval_expr(expr.stop, env) if expr.stop is not None else None
            step = self._eval_expr(expr.step, env) if expr.step is not None else None
            try:
                return obj[slice(start, stop, step)]
            except TypeError as exc:
                raise RuntimeError_(str(exc), line=expr.line, filename=self.filename) from None

        raise RuntimeError_(f"Unsupported expression: {type(expr).__name__}", line=expr.line, filename=self.filename)

    def _get_attr(self, obj: Any, attr: str, line: int) -> Any:
        if isinstance(obj, StructInstance):
            if attr in obj._data:
                return obj._data[attr]
            if attr in obj._struct_type.methods:
                method = obj._struct_type.methods[attr]
                return BoundMethod(obj, lambda *a, **kw: self._call(method, [obj, *a], kw, line=line))
            raise RuntimeError_(
                f"Struct '{obj._struct_type.name}' has no field or method '{attr}'",
                line=line,
                filename=self.filename,
            )

        if isinstance(obj, Namespace):
            if attr in obj._members:
                return obj._members[attr]
            raise RuntimeError_(f"Module '{obj._name}' has no attribute '{attr}'", line=line, filename=self.filename)

        if isinstance(obj, str):
            str_methods: dict[str, Callable[..., Any]] = {
                "upper": lambda: obj.upper(),
                "lower": lambda: obj.lower(),
                "strip": lambda chars=None: obj.strip(chars),
                "split": lambda sep=None: obj.split(sep),
                "replace": lambda old, new: obj.replace(str(old), str(new)),
                "startswith": lambda p: obj.startswith(str(p)),
                "endswith": lambda s: obj.endswith(str(s)),
                "join": lambda xs: obj.join(format_value(x) for x in xs),
                "contains": lambda sub: str(sub) in obj,
                "len": lambda: len(obj),
            }
            if attr in str_methods:
                return str_methods[attr]

        if isinstance(obj, list):
            list_methods: dict[str, Callable[..., Any]] = {
                "append": lambda x: (obj.append(x), obj)[1],
                "push": lambda x: (obj.append(x), obj)[1],
                "pop": lambda: obj.pop(),
                "extend": lambda xs: (obj.extend(xs), obj)[1],
                "reverse": lambda: (obj.reverse(), obj)[1],
                "sort": lambda: (obj.sort(), obj)[1],
                "len": lambda: len(obj),
                "contains": lambda x: x in obj,
                "join": lambda sep="": str(sep).join(format_value(x) for x in obj),
            }
            if attr in list_methods:
                return list_methods[attr]

        if isinstance(obj, dict):
            dict_methods: dict[str, Callable[..., Any]] = {
                "keys": lambda: list(obj.keys()),
                "values": lambda: list(obj.values()),
                "items": lambda: [[k, v] for k, v in obj.items()],
                "get": lambda k, default=None: obj.get(k, default),
                "contains": lambda k: k in obj,
                "len": lambda: len(obj),
            }
            if attr in dict_methods:
                return dict_methods[attr]

        raise RuntimeError_(
            f"Object of type '{type_name_of(obj)}' has no attribute '{attr}'",
            line=line,
            filename=self.filename,
        )

    def _call(self, callee: Any, args: list[Any], kwargs: dict[str, Any], line: int = 0) -> Any:
        if isinstance(callee, BoundMethod):
            return callee.fn(*args, **kwargs)

        if isinstance(callee, StructType):
            data: dict[str, Any] = {}
            if len(args) > len(callee.fields):
                raise RuntimeError_(
                    f"Struct '{callee.name}' takes at most {len(callee.fields)} arguments, got {len(args)}",
                    line=line,
                    filename=self.filename,
                )
            for fld, val in zip(callee.fields, args):
                data[fld.name] = val
            for k, v in kwargs.items():
                if not any(f.name == k for f in callee.fields):
                    raise RuntimeError_(
                        f"Struct '{callee.name}' has no field '{k}'",
                        line=line,
                        filename=self.filename,
                    )
                data[k] = v
            for fld in callee.fields:
                if fld.name not in data:
                    if fld.default is not None:
                        data[fld.name] = self._eval_expr(fld.default, self.globals)
                    else:
                        raise RuntimeError_(
                            f"Missing required field '{fld.name}' for struct '{callee.name}'",
                            line=line,
                            filename=self.filename,
                        )
                self._assert_type(data[fld.name], fld.type_ann, f"field '{callee.name}.{fld.name}'", line)
            return StructInstance(callee, data)

        if isinstance(callee, AchillesFunction):
            fn_env = Environment(parent=callee.closure)
            if len(args) > len(callee.params):
                raise RuntimeError_(
                    f"Function '{callee.name}' takes at most {len(callee.params)} arguments, got {len(args)}",
                    line=line,
                    filename=self.filename,
                )
            bound: dict[str, Any] = {}
            for param, val in zip(callee.params, args):
                bound[param.name] = val
            for k, v in kwargs.items():
                if not any(p.name == k for p in callee.params):
                    raise RuntimeError_(
                        f"Function '{callee.name}' got unexpected keyword argument '{k}'",
                        line=line,
                        filename=self.filename,
                    )
                bound[k] = v
            for param in callee.params:
                if param.name not in bound:
                    if param.default is not None:
                        bound[param.name] = self._eval_expr(param.default, callee.closure)
                    else:
                        raise RuntimeError_(
                            f"Missing required argument '{param.name}' for function '{callee.name}'",
                            line=line,
                            filename=self.filename,
                        )
                self._assert_type(bound[param.name], param.type_ann, f"parameter '{param.name}'", line)
                fn_env.define(param.name, bound[param.name])

            if callee.is_lambda:
                assert isinstance(callee.body, ast.Expr)
                result = self._eval_expr(callee.body, fn_env)
                self._assert_type(result, callee.return_type, f"return value of '{callee.name}'", line)
                return result

            assert isinstance(callee.body, list)
            result = None
            try:
                self._exec_block(callee.body, fn_env)
            except _ReturnSignal as sig:
                result = sig.value
            self._assert_type(result, callee.return_type, f"return value of '{callee.name}'", line)
            return result

        if callable(callee):
            try:
                return callee(*args, **kwargs)
            except AchillesError:
                raise
            except Exception as exc:
                raise RuntimeError_(str(exc), line=line, filename=self.filename) from None

        raise RuntimeError_(
            f"Object of type '{type_name_of(callee)}' is not callable",
            line=line,
            filename=self.filename,
        )

    def _apply_binary_op(self, op: str, left: Any, right: Any, line: int) -> Any:
        try:
            if op == "+":
                if isinstance(left, str) or isinstance(right, str):
                    if isinstance(left, str) and isinstance(right, str):
                        return left + right
                    return format_value(left) + format_value(right)
                return left + right
            if op == "-":
                return left - right
            if op == "*":
                return left * right
            if op == "/":
                if right == 0:
                    raise RuntimeError_("Division by zero", line=line, filename=self.filename)
                return left / right
            if op == "//":
                if right == 0:
                    raise RuntimeError_("Division by zero", line=line, filename=self.filename)
                return left // right
            if op == "%":
                if right == 0:
                    raise RuntimeError_("Modulo by zero", line=line, filename=self.filename)
                return left % right
            if op == "**":
                return left ** right
            if op == "==":
                if isinstance(left, bool) != isinstance(right, bool):
                    return False
                return left == right
            if op == "!=":
                if isinstance(left, bool) != isinstance(right, bool):
                    return True
                return left != right
            if op == "<":
                return left < right
            if op == "<=":
                return left <= right
            if op == ">":
                return left > right
            if op == ">=":
                return left >= right
            if op == "in":
                return left in right
            if op == "not in":
                return left not in right
        except AchillesError:
            raise
        except Exception as exc:
            raise RuntimeError_(f"Operator '{op}' error: {exc}", line=line, filename=self.filename) from None

        raise RuntimeError_(f"Unknown operator '{op}'", line=line, filename=self.filename)

    @staticmethod
    def _is_truthy(val: Any) -> bool:
        return bool(val)


def run_source(source: str, stdout: TextIO | None = None, filename: str = "<stdin>") -> Any:
    """Parse and run AchillesPY source code."""
    interp = Interpreter(stdout=stdout, filename=filename)
    return interp.run(source, filename=filename)
