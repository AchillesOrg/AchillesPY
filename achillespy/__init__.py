"""AchillesPY: Python-like readability, compiled into standalone native executables."""

from __future__ import annotations

from .codegen import build_native, emit_c_source
from .errors import AchillesError, BuildError, LexError, ParseError, RuntimeError_, TypeCheckError
from .explain import explain_source
from .interpreter import Interpreter, run_source
from .parser import parse_source

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "AchillesError",
    "BuildError",
    "LexError",
    "ParseError",
    "RuntimeError_",
    "TypeCheckError",
    "Interpreter",
    "parse_source",
    "run_source",
    "explain_source",
    "emit_c_source",
    "build_native",
]
