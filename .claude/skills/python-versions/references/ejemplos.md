# Ejemplos

Verificados con `uv run --no-project --python 3.15` y `--python 3.14` en diciembre de 2026.

## Auditor AST de migración

Detecta el `__future__` de anotaciones (`MIG001`), `__annotations__` crudo (`MIG002`), `sqlite3.connect()` con más de un posicional (`MIG003`) y `is_reserved()` (`MIG004`). Corre con `uv run --python 3.15 audit.py src/`; `--self-test` comprueba el propio auditor.

```python
"""AST auditor for the migration from Python 3.12/3.13 to 3.14/3.15."""

import ast
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

IGNORED_DIRS = frozenset(
    {".git", ".hg", ".mypy_cache", ".pytest_cache", ".ruff_cache", ".venv",
     "__pycache__", "build", "dist", "node_modules", "venv"}
)


@dataclass(slots=True, frozen=True, kw_only=True)
class MigrationViolation:
    file_path: Path
    line: int
    code: str
    message: str


def _is_ignored(path: Path, root: Path) -> bool:
    rel_parts = path.relative_to(root).parts[:-1]
    return any(part in IGNORED_DIRS or part.startswith(".") for part in rel_parts)


def _is_getattr_annotations(node: ast.Call) -> bool:
    if not (isinstance(node.func, ast.Name) and node.func.id == "getattr"):
        return False
    if len(node.args) < 2:
        return False
    attr_arg = node.args[1]
    return isinstance(attr_arg, ast.Constant) and attr_arg.value == "__annotations__"


def _is_positional_sqlite_connect(node: ast.Call) -> bool:
    is_connect = (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "connect"
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == "sqlite3"
    )
    return is_connect and len(node.args) > 1


def _violation(path: Path, node: ast.AST, code: str, message: str) -> MigrationViolation:
    return MigrationViolation(
        file_path=path, line=getattr(node, "lineno", 0), code=code, message=message
    )


def _check_call(node: ast.Call, path: Path) -> MigrationViolation | None:
    if _is_getattr_annotations(node):
        return _violation(
            path, node, "MIG002",
            "Use annotationlib.get_annotations(..., format=Format.FORWARDREF).",
        )
    if _is_positional_sqlite_connect(node):
        return _violation(
            path, node, "MIG003",
            "sqlite3.connect() takes keyword-only arguments after 'database' in 3.15.",
        )
    if (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "is_reserved"
        and not node.args
        and not node.keywords
    ):
        return _violation(
            path, node, "MIG004",
            "PurePath.is_reserved() was removed in 3.15; use ntpath.isreserved().",
        )
    return None


def scan_source_ast(source: str, file_path: Path) -> list[MigrationViolation]:
    tree = ast.parse(source, filename=str(file_path))
    found: list[MigrationViolation] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            found.extend(
                _violation(file_path, node, "MIG001",
                           "Remove 'from __future__ import annotations' (deprecated in 3.14).")
                for alias in node.names
                if alias.name == "annotations"
            )
        elif isinstance(node, ast.Attribute) and node.attr == "__annotations__":
            found.append(
                _violation(file_path, node, "MIG002",
                           "Use annotationlib.get_annotations(..., format=Format.FORWARDREF).")
            )
        elif isinstance(node, ast.Call) and (hit := _check_call(node, file_path)):
            found.append(hit)
    found.sort(key=lambda v: (v.line, v.code))
    return found


def scan_directory(root_dir: Path) -> list[MigrationViolation]:
    found: list[MigrationViolation] = []
    for py_file in sorted(root_dir.rglob("*.py")):
        if _is_ignored(py_file, root_dir):
            continue
        found.extend(scan_source_ast(py_file.read_text(encoding="utf-8"), py_file))
    return found


def _run_self_test() -> None:
    sample = (
        "from __future__ import annotations\n"
        "import sqlite3\n"
        "from pathlib import PureWindowsPath\n"
        "def f(cls):\n"
        "    a = cls.__annotations__\n"
        "    b = getattr(cls, '__annotations__', {})\n"
        "    c = sqlite3.connect(':memory:', 5.0)\n"
        "    d = PureWindowsPath('CON').is_reserved()\n"
        "    return a, b, c, d\n"
    )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "app.py").write_text(sample, encoding="utf-8")
        venv_dir = root / ".venv" / "lib"
        venv_dir.mkdir(parents=True)
        (venv_dir / "ignored.py").write_text(sample, encoding="utf-8")
        codes = [v.code for v in scan_directory(root)]
        assert codes == ["MIG001", "MIG002", "MIG002", "MIG003", "MIG004"], codes


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[1] == "--self-test":
        _run_self_test()
        return 0
    target = Path(argv[1]) if len(argv) > 1 else Path()
    violations = scan_directory(target)
    for v in violations:
        sys.stderr.write(f"{v.file_path}:{v.line} [{v.code}] {v.message}\n")
    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
```

## Sonda de capacidades del runtime

`sys.abi_info` existe desde 3.15; en 3.14 el free-threading se infiere de `sys._is_gil_enabled()`.

```python
import sys
from dataclasses import dataclass


@dataclass(slots=True, frozen=True, kw_only=True)
class RuntimeProfile:
    version: str
    gil_enabled: bool
    free_threaded_abi: bool
    utf8_mode: bool


def inspect_runtime() -> RuntimeProfile:
    gil_fn = getattr(sys, "_is_gil_enabled", None)
    gil_enabled = bool(gil_fn()) if callable(gil_fn) else True
    abi_info = getattr(sys, "abi_info", None)
    free_threaded = bool(abi_info.free_threaded) if abi_info is not None else not gil_enabled
    return RuntimeProfile(
        version=f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
        gil_enabled=gil_enabled,
        free_threaded_abi=free_threaded,
        utf8_mode=bool(sys.flags.utf8_mode),
    )


if __name__ == "__main__":
    profile = inspect_runtime()
    assert profile.version.startswith(("3.14.", "3.15."))
    if sys.version_info >= (3, 15):
        assert hasattr(sys, "abi_info")
        assert profile.utf8_mode is True
```

## Contraste: API removida y firma posicional

```python
# ❌ En 3.15 falla (en 3.14 solo avisa): PurePath.is_reserved() fue removido y
# sqlite3.connect() exige timeout por nombre
import sqlite3
import tempfile
from pathlib import Path, PureWindowsPath


def open_legacy_db(db_path: str) -> sqlite3.Connection:
    if PureWindowsPath(db_path).is_reserved():  # AttributeError en 3.15
        raise ValueError(f"Reserved path name: {db_path}")
    return sqlite3.connect(db_path, 10.0)  # TypeError en 3.15


if __name__ == "__main__":
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            open_legacy_db(str(Path(tmpdir) / "app.db")).close()
    except (AttributeError, TypeError) as exc:
        print("expected failure:", type(exc).__name__)
```

```python
# ✅ ≥3.14: sin PEP 563, ntpath.isreserved() desde cualquier SO y timeout por nombre
import ntpath
import sqlite3
import tempfile
from pathlib import Path


def open_modern_db(db_path: str) -> sqlite3.Connection:
    # os.path.isreserved solo existe en Windows; ':memory:' es un marcador de SQLite
    if db_path != ":memory:" and ntpath.isreserved(Path(db_path).name):
        raise ValueError(f"Reserved path name: {db_path}")
    return sqlite3.connect(db_path, timeout=10.0)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmpdir:
        open_modern_db(str(Path(tmpdir) / "app.db")).close()
    open_modern_db(":memory:").close()
```

## Contraste: leer anotaciones

```python
# ❌ En 3.14 evalúa con Format.VALUE: NameError ante una referencia adelantada
class Node:
    next: Later


print(Node.__annotations__)
```

```python
# ✅ Tolera referencias adelantadas
from annotationlib import Format, get_annotations


class Node:
    next: Later  # noqa: F821  (se define después)


class Later: ...


print(get_annotations(Node, format=Format.FORWARDREF))
```
