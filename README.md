<img src="assets/logo.svg" alt="AchillesPY logo" width="128" height="128" />

# AchillesPY (`achpy`)

**Python-like readability, compiled into standalone native executables without an interpreter dependency.**

AchillesPY (`.apy`) is a zero-dependency, Python-inspired programming language from AchillesOrg with modern ergonomics:

- **Standalone Native AOT Compilation** (`achpy build file.apy -o app`) — compiles `.apy` to clean, self-contained C11 and builds a real native executable with zero Python runtime dependency.
- **Signature Achilles Explain Mode** (`achpy file.apy --explain` / `achpy explain file.apy`) — deterministic offline AST explainer detailing line-by-line control flow, types, pipelines, and stack vs. heap allocation behavior.
- **Pipe Operator (`|>`)** — readable left-to-right data pipelines (`[1, 2, 3] |> map(fn(x) => x * 2) |> sum`).
- **Arrow Lambdas** — concise anonymous functions (`fn(x) => x + 1`).
- **`const` & `let` Bindings** — immutable constants alongside scoped mutable bindings and Python-style assignment.
- **Structs** — concise data records with auto-generated constructors, structural equality, and pretty-printing.
- **Pattern Matching (`match / case`)** — literals, OR patterns (`|`), wildcards (`_`), list destructuring, struct destructuring, and `if` guards.
- **Optional Type Annotations** — runtime-checked parameter, variable, field, and return types (`def add(a: int, b: int) -> int:`).
- **String Interpolation** — `"Hello, {name}!"`, lists, dicts, `for`/`while`/`if`/`elif`/`else`, `try`/`catch`/`throw`, closures, recursion, and a rich built-in standard library.

## Quick Install

```sh
curl -fsSL https://hub.mandrusia.tech/AchillesOrg/AchillesPY/raw/main/install.sh | sh
```

## Installation

Requires Python 3.10+ (zero external runtime dependencies) and a system C compiler (`cc`, `clang`, or `gcc`) for `achpy build`.

```bash
pip install -e .
```

Or run directly from source without installing:

```bash
PYTHONPATH=. python3 -m achillespy.cli examples/pipeline.apy
```

## CLI Usage

```bash
# Run a program with the built-in interpreter
achpy examples/hello.apy
achpy run examples/pipeline.apy

# Compile to a standalone native executable (zero Python runtime required!)
achpy build examples/calculator.apy -o calculator
./calculator

# Inspect generated standalone C11 code
achpy emit-c examples/pipeline.apy

# Signature Achilles Explain Mode (offline, deterministic)
achpy examples/calculator.apy --explain
achpy explain examples/pipeline.apy

# Syntax check without executing
achpy check examples/structs_match.apy

# Interactive REPL
achpy repl

# Version
achpy --version
```

## Quick Taste

```python
struct Expr:
    op: str
    left: float
    right: float

def evaluate(e: Expr) -> float:
    match e:
        case Expr("+", a, b):
            return a + b
        case Expr("*", a, b):
            return a * b
        case Expr("/", a, b):
            if b == 0.0:
                throw "Division by zero"
            return a / b
        case _:
            throw "Unknown operator"

const total = [1, 2, 3, 4, 5] |> filter(fn(x) => x % 2 == 1) |> map(fn(x) => x * 10) |> sum
print("Total: {total}")
```

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

MIT — see [LICENSE](LICENSE).
