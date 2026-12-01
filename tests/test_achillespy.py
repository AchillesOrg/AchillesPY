"""Comprehensive unit tests for AchillesPY."""

from __future__ import annotations

import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from achillespy import (
    __version__,
    BuildError,
    LexError,
    ParseError,
    RuntimeError_,
    TypeCheckError,
    build_native,
    emit_c_source,
    explain_source,
    parse_source,
    run_source,
)
from achillespy.cli import main as cli_main

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"


def run_capture(code: str) -> str:
    buf = io.StringIO()
    run_source(code, stdout=buf, filename="<test>")
    return buf.getvalue()


class TestCoreLanguage(unittest.TestCase):
    def test_arithmetic_and_precedence(self) -> None:
        out = run_capture(
            """
print(2 + 3 * 4)
print((2 + 3) * 4)
print(2 ** 3 ** 2)
print(17 // 5, 17 % 5)
print(-5 + 10)
"""
        )
        self.assertEqual(out, "14\n20\n512\n3 2\n5\n")

    def test_const_let_and_immutability(self) -> None:
        out = run_capture(
            """
const PI = 3.14
let x = 10
x += 5
print(PI, x)
"""
        )
        self.assertEqual(out, "3.14 15\n")

        with self.assertRaises(RuntimeError_):
            run_capture(
                """
const LIMIT = 100
LIMIT = 200
"""
            )

    def test_string_interpolation_and_escapes(self) -> None:
        out = run_capture(
            r"""
const name = "Achilles"
const n = 7
print("Hello, {name}! 2 * {n} = {2 * n}")
print("Braces: {{literal}}")
print('Plain {not_interpolated}')
"""
        )
        self.assertEqual(
            out,
            "Hello, Achilles! 2 * 7 = 14\nBraces: {literal}\nPlain {not_interpolated}\n",
        )

    def test_pipe_operator_and_arrow_lambdas(self) -> None:
        out = run_capture(
            """
const res = [1, 2, 3] |> map(fn(x) => x * 2) |> sum
print(res)

def sub(a: int, b: int) -> int:
    return a - b

print(10 |> sub(_, 3))
print(5 |> (fn(x) => x * x))
"""
        )
        self.assertEqual(out, "12\n7\n25\n")

    def test_functions_recursion_and_closures(self) -> None:
        out = run_capture(
            """
def fact(n: int) -> int:
    if n <= 1:
        return 1
    return n * fact(n - 1)

print(fact(6))

def make_counter(start: int):
    let count = start
    def next_val():
        count += 1
        return count
    return next_val

const c = make_counter(10)
print(c(), c(), c())
"""
        )
        self.assertEqual(out, "720\n11 12 13\n")

    def test_type_annotations_runtime_checks(self) -> None:
        out = run_capture(
            """
def add(a: int, b: int) -> int:
    return a + b

print(add(3, 4))
"""
        )
        self.assertEqual(out, "7\n")

        with self.assertRaises(TypeCheckError):
            run_capture(
                """
def add(a: int, b: int) -> int:
    return a + b

add("oops", 4)
"""
            )

    def test_structs_pretty_print_equality_and_methods(self) -> None:
        out = run_capture(
            """
struct Vec2:
    x: float
    y: float = 0.0

    def mag_sq(self) -> float:
        return self.x * self.x + self.y * self.y

const a = Vec2(3.0, 4.0)
const b = Vec2(x=3.0, y=4.0)
const c = Vec2(5.0)
print(a)
print(a == b, a == c)
print(a.mag_sq())
print(c)
"""
        )
        self.assertEqual(
            out,
            "Vec2(x=3.0, y=4.0)\nTrue False\n25.0\nVec2(x=5.0, y=0.0)\n",
        )

    def test_match_case_patterns(self) -> None:
        out = run_capture(
            """
struct Pair:
    a: int
    b: int

def test_match(v):
    match v:
        case 0:
            return "zero"
        case 1 | 2:
            return "small"
        case Pair(x, y) if x == y:
            return "same:{x}"
        case Pair(a=10, b=y):
            return "ten:{y}"
        case [head, *tail]:
            return "head={head},rest={len(tail)}"
        case _:
            return "other"

print(test_match(0))
print(test_match(2))
print(test_match(Pair(5, 5)))
print(test_match(Pair(10, 99)))
print(test_match([1, 2, 3, 4]))
print(test_match("hi"))
"""
        )
        self.assertEqual(out, "zero\nsmall\nsame:5\nten:99\nhead=1,rest=3\nother\n")

    def test_lists_dicts_loops_and_stdlib(self) -> None:
        out = run_capture(
            """
let xs = [3, 1, 4, 1, 5]
print(sorted(xs))
print(xs[1:4])
let d = {"a": 1, "b": 2}
d["c"] = 3
print(len(d), d["b"], "c" in d)
print(math.floor(3.9), math.ceil(3.1), int(math.sqrt(16)))

let total = 0
for i in range(1, 6):
    if i == 3:
        continue
    total += i
print(total)
"""
        )
        self.assertEqual(out, "[1, 1, 3, 4, 5]\n[1, 4, 1]\n3 2 True\n3 4 4\n12\n")

    def test_try_catch_finally_and_throw(self) -> None:
        out = run_capture(
            """
try:
    throw "boom"
catch err:
    print("caught:", err)
finally:
    print("done")

try:
    const x = 10 / 0
catch e:
    print("div:", e)
"""
        )
        self.assertEqual(out, "caught: boom\ndone\ndiv: Division by zero\n")

    def test_lex_and_parse_errors(self) -> None:
        with self.assertRaises(LexError):
            parse_source('x = "unterminated')
        with self.assertRaises(ParseError):
            parse_source("def ():\n    pass\n")


class TestExplainMode(unittest.TestCase):
    def test_explain_pipeline_and_memory(self) -> None:
        code = (EXAMPLES / "pipeline.apy").read_text(encoding="utf-8")
        explanation = explain_source(code, filename="pipeline.apy")
        self.assertIn("AchillesPY Explain Mode: pipeline.apy", explanation)
        self.assertIn("Pipeline (", explanation)
        self.assertIn("const (immutable)", explanation)
        self.assertIn("Memory model", explanation)
        self.assertIn("heap allocation site(s)", explanation)

    def test_explain_calculator(self) -> None:
        code = (EXAMPLES / "calculator.apy").read_text(encoding="utf-8")
        explanation = explain_source(code, filename="calculator.apy")
        self.assertIn("Define struct `Expr`", explanation)
        self.assertIn("Define function `evaluate", explanation)
        self.assertIn("Match `e`", explanation)
        self.assertIn("Try block", explanation)

    def test_explain_is_deterministic(self) -> None:
        code = (EXAMPLES / "structs_match.apy").read_text(encoding="utf-8")
        first = explain_source(code, filename="structs_match.apy")
        second = explain_source(code, filename="structs_match.apy")
        self.assertEqual(first, second)


class TestNativeBuildAndExamples(unittest.TestCase):
    def _verify_example_interpreted_and_native(self, example_name: str) -> str:
        path = EXAMPLES / example_name
        source = path.read_text(encoding="utf-8")

        # 1. Run via interpreter
        interp_out = run_capture(source)
        self.assertTrue(len(interp_out.strip()) > 0)

        # 2. Emit C and compile to standalone native binary
        c_code = emit_c_source(source, filename=str(path))
        self.assertIn("int main(void)", c_code)

        with tempfile.TemporaryDirectory() as tmpdir:
            bin_path = Path(tmpdir) / path.stem
            built = build_native(source, bin_path, filename=str(path))
            self.assertTrue(built.exists())

            # 3. Execute standalone native binary with clean env (no PYTHONPATH needed)
            proc = subprocess.run([str(built)], capture_output=True, text=True, check=True)
            self.assertEqual(
                proc.stdout,
                interp_out,
                f"Native binary output differed from interpreter for {example_name}",
            )
        return interp_out

    def test_example_hello_native_matches_interpreter(self) -> None:
        out = self._verify_example_interpreted_and_native("hello.apy")
        self.assertIn("Hello, World! Welcome to AchillesPY v1!", out)
        self.assertIn("Liftoff!", out)

    def test_example_pipeline_native_matches_interpreter(self) -> None:
        out = self._verify_example_interpreted_and_native("pipeline.apy")
        self.assertIn("Doubled sum of [1, 2, 3]: 12", out)
        self.assertIn("Banner: ACHILLES - PY - NATIVE", out)
        self.assertIn("10 scaled by 3 + 5 = 35", out)

    def test_example_structs_match_native_matches_interpreter(self) -> None:
        out = self._verify_example_interpreted_and_native("structs_match.apy")
        self.assertIn("Point(x=0.0, y=0.0) -> origin", out)
        self.assertIn("Point(x=4.0, y=4.0) -> on the diagonal (4.0, 4.0)", out)
        self.assertIn("HTTP 404: client error", out)

    def test_example_calculator_native_matches_interpreter(self) -> None:
        out = self._verify_example_interpreted_and_native("calculator.apy")
        self.assertIn("=== AchillesPY Calculator ===", out)
        self.assertIn("12.5 + 7.5 = 20.0", out)
        self.assertIn("2.0 ^ 8.0 = 256.0", out)
        self.assertIn("10.0 / 0.0 -> ERROR: Division by zero in calculator", out)
        self.assertIn("Valid results: 5 | Sum: 402.0 | Max: 256.0", out)


class TestCLI(unittest.TestCase):
    def test_cli_version_check_explain_and_build(self) -> None:
        # --version
        proc = subprocess.run(
            [sys.executable, "-m", "achillespy.cli", "--version"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(proc.stdout.strip(), f"AchillesPY {__version__}")

        # check
        proc = subprocess.run(
            [sys.executable, "-m", "achillespy.cli", "check", str(EXAMPLES / "calculator.apy")],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("OK:", proc.stdout)

        # --explain flag shorthand
        proc = subprocess.run(
            [sys.executable, "-m", "achillespy.cli", str(EXAMPLES / "calculator.apy"), "--explain"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertIn("AchillesPY Explain Mode:", proc.stdout)
        self.assertIn("Define struct `Expr`", proc.stdout)

        # build via CLI and run produced executable
        with tempfile.TemporaryDirectory() as tmpdir:
            out_bin = Path(tmpdir) / "calc_bin"
            proc = subprocess.run(
                [sys.executable, "-m", "achillespy.cli", "build", str(EXAMPLES / "calculator.apy"), "-o", str(out_bin)],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("Built native executable:", proc.stdout)
            run_proc = subprocess.run([str(out_bin)], capture_output=True, text=True, check=True)
            self.assertIn("=== AchillesPY Calculator ===", run_proc.stdout)
            self.assertIn("Valid results: 5 | Sum: 402.0 | Max: 256.0", run_proc.stdout)


if __name__ == "__main__":
    unittest.main()
