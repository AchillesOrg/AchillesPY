"""Command-line interface for AchillesPY (`achpy` / `achillespy`)."""

from __future__ import annotations

import sys
from pathlib import Path

from . import __version__
from .codegen import build_native, emit_c_source
from .errors import AchillesError
from .explain import explain_source
from .interpreter import Interpreter, format_value, run_source
from .parser import parse_source


_HELP = f"""AchillesPY {__version__} — Python-like readability, compiled to standalone native executables.

Usage:
  achpy <file.apy> [--explain]          Run an AchillesPY program (or explain it)
  achpy run <file.apy> [--explain]      Run an AchillesPY program
  achpy build <file.apy> [-o <out>]     Compile to a standalone native executable
  achpy emit-c <file.apy> [-o <out.c>]  Emit standalone C11 source code
  achpy explain <file.apy>              Explain code line-by-line (types, pipelines, memory)
  achpy check <file.apy>                Check syntax without executing
  achpy repl                            Start an interactive REPL
  achpy --version                       Show version
  achpy --help                          Show this help message
"""


def _read_source(path_str: str) -> tuple[str, str]:
    p = Path(path_str)
    if not p.exists():
        print(f"Error: file not found: {path_str}", file=sys.stderr)
        sys.exit(1)
    return p.read_text(encoding="utf-8"), str(p)


def _run_repl() -> int:
    print(f"AchillesPY {__version__} REPL (type 'exit' or Ctrl-D to quit)")
    interp = Interpreter(filename="<repl>")
    buf: list[str] = []
    while True:
        prompt = "... " if buf else ">>> "
        try:
            line = input(prompt)
        except EOFError:
            print()
            break
        except KeyboardInterrupt:
            print()
            buf.clear()
            continue

        stripped = line.strip()
        if not buf and stripped in ("exit", "quit", "exit()", "quit()"):
            break

        if not buf and not stripped:
            continue

        buf.append(line)
        # Continue collecting lines while inside an indented block
        if stripped.endswith(":") or (len(buf) > 1 and line != ""):
            continue

        code = "\n".join(buf)
        buf.clear()
        try:
            result = interp.run(code, filename="<repl>")
            if result is not None:
                print(format_value(result, repr_str=True))
        except AchillesError as exc:
            print(exc.format(), file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(_HELP.strip())
        return 0

    if args[0] in ("-V", "--version"):
        print(f"AchillesPY {__version__}")
        return 0

    cmd = args[0]
    try:
        if cmd == "repl":
            return _run_repl()

        if cmd == "check":
            if len(args) < 2:
                print("Usage: achpy check <file.apy>", file=sys.stderr)
                return 2
            source, fname = _read_source(args[1])
            parse_source(source, filename=fname)
            print(f"OK: {fname}")
            return 0

        if cmd == "explain":
            if len(args) < 2:
                print("Usage: achpy explain <file.apy>", file=sys.stderr)
                return 2
            source, fname = _read_source(args[1])
            sys.stdout.write(explain_source(source, filename=fname))
            return 0

        if cmd == "emit-c":
            if len(args) < 2:
                print("Usage: achpy emit-c <file.apy> [-o <out.c>]", file=sys.stderr)
                return 2
            source, fname = _read_source(args[1])
            c_code = emit_c_source(source, filename=fname)
            if "-o" in args:
                idx = args.index("-o")
                if idx + 1 >= len(args):
                    print("Error: -o requires an output path", file=sys.stderr)
                    return 2
                Path(args[idx + 1]).write_text(c_code, encoding="utf-8")
            else:
                sys.stdout.write(c_code)
            return 0

        if cmd == "build":
            if len(args) < 2:
                print("Usage: achpy build <file.apy> [-o <out>]", file=sys.stderr)
                return 2
            source, fname = _read_source(args[1])
            out_path: Path
            if "-o" in args:
                idx = args.index("-o")
                if idx + 1 >= len(args):
                    print("Error: -o requires an output path", file=sys.stderr)
                    return 2
                out_path = Path(args[idx + 1])
            else:
                out_path = Path(Path(fname).stem)
            built = build_native(source, out_path, filename=fname)
            print(f"Built native executable: {built}")
            return 0

        if cmd == "run":
            if len(args) < 2:
                print("Usage: achpy run <file.apy> [--explain]", file=sys.stderr)
                return 2
            source, fname = _read_source(args[1])
            if "--explain" in args:
                sys.stdout.write(explain_source(source, filename=fname))
                return 0
            run_source(source, filename=fname)
            return 0

        # Shorthand: `achpy file.apy [--explain]`
        source, fname = _read_source(cmd)
        if "--explain" in args:
            sys.stdout.write(explain_source(source, filename=fname))
            return 0
        run_source(source, filename=fname)
        return 0

    except AchillesError as exc:
        print(exc.format(), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
