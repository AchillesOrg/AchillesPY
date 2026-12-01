"""Error types for AchillesPY."""

from __future__ import annotations


class AchillesError(Exception):
    """Base error for all AchillesPY diagnostics."""

    def __init__(self, message: str, line: int | None = None, col: int | None = None, filename: str = "<stdin>") -> None:
        self.message = message
        self.line = line
        self.col = col
        self.filename = filename
        super().__init__(self.format())

    def format(self) -> str:
        kind = self.__class__.__name__.removesuffix("_")
        if self.line is not None:
            loc = f"{self.filename}:{self.line}"
            if self.col is not None:
                loc += f":{self.col}"
            return f"{kind} at {loc}: {self.message}"
        return f"{kind}: {self.message}"


class LexError(AchillesError):
    """Raised on invalid tokens or indentation."""


class ParseError(AchillesError):
    """Raised on syntax errors."""


class RuntimeError_(AchillesError):
    """Raised on runtime evaluation errors."""


class TypeCheckError(RuntimeError_):
    """Raised when a runtime type annotation check fails."""


class BuildError(AchillesError):
    """Raised when C codegen or native compilation fails."""
