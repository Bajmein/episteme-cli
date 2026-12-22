# Ejemplos verificados

Python `≥3.14`, verificados en 3.15.0 en diciembre de 2026. Cada bloque `# snippet:` es un archivo autónomo. Los ❌ muestran el defecto; los ✅ son la forma recomendada.

## Errores: jerarquía, from exc / from None, PEP 758, Result, except*

```python
# snippet: errors_ok.py
import sqlite3
from dataclasses import dataclass
from decimal import Decimal


class AppError(Exception):
    def __init__(self, message: str, *, code: str = "GENERIC_APP_ERROR") -> None:
        super().__init__(message)
        self.code = code


class InfrastructureUnavailableError(AppError):
    def __init__(self, detail: str) -> None:
        super().__init__(f"Infraestructura no disponible: {detail}", code="INFRASTRUCTURE_UNAVAILABLE")


def fetch_balance(cursor: sqlite3.Cursor, account_id: str) -> Decimal:
    try:
        row = cursor.execute("SELECT balance FROM ledger WHERE account_id = ?", (account_id,)).fetchone()
        if row is None:
            raise AppError(f"Cuenta {account_id} no existe", code="ENTITY_NOT_FOUND")
        return Decimal(str(row[0]))
    except sqlite3.OperationalError as exc:
        err = InfrastructureUnavailableError("consulta fallida")
        err.add_note(f"account_id={account_id}")
        raise err from exc  # interno: conserva __cause__
    except ArithmeticError:
        raise AppError("Formato numérico corrupto", code="DATA_CORRUPTION") from None  # público


def classify(action: object) -> str:
    try:
        if callable(action):
            action()
        return "ok"
    except ConnectionResetError, TimeoutError, BrokenPipeError:  # PEP 758: sin `as`, sin paréntesis
        return "retry"
    except (ValueError, KeyError) as exc:  # con `as`, paréntesis obligatorios
        return f"invalid:{exc}"


@dataclass(frozen=True, slots=True)
class Ok[T]:
    value: T


@dataclass(frozen=True, slots=True)
class Err[E]:
    error: E


type Result[T, E] = Ok[T] | Err[E]


def compute_tax(gross: Decimal, rate: Decimal) -> Result[Decimal, str]:
    if not gross.is_finite() or gross < 0:
        return Err("El ingreso bruto debe ser finito y >= 0")
    if not rate.is_finite() or not (Decimal(0) <= rate <= Decimal(1)):
        return Err("La tasa debe estar en [0, 1]")
    return Ok((gross * rate).quantize(Decimal("0.01")))


def split_failures() -> tuple[list[str], int]:
    values: list[str] = []
    timeouts = 0
    group = ExceptionGroup("lote", [ValueError("a"), TimeoutError("t"), ValueError("b")])
    try:
        raise group
    except* ValueError as vg:
        values.extend(str(e) for e in vg.exceptions)
    except* TimeoutError as tg:
        timeouts += len(tg.exceptions)
    return values, timeouts


if __name__ == "__main__":
    match compute_tax(Decimal("1000.00"), Decimal("0.19")):
        case Ok(tax):
            assert tax == Decimal("190.00")
        case Err(reason):
            raise AssertionError(reason)
    assert isinstance(compute_tax(Decimal(-10), Decimal("0.19")), Err)
    assert classify(lambda: (_ for _ in ()).throw(TimeoutError())) == "retry"
    assert split_failures() == (["a", "b"], 1)
    conn = sqlite3.connect(":memory:")
    try:
        try:
            fetch_balance(conn.cursor(), "acc-1")
            raise AssertionError("debió fallar")
        except InfrastructureUnavailableError as exc:
            assert isinstance(exc.__cause__, sqlite3.OperationalError)
            assert "account_id=acc-1" in exc.__notes__
    finally:
        conn.close()
```

```python
# snippet: finally_bad.py
# ❌ return en finally: PEP 765 (SyntaxWarning en >=3.14, ruff B012) y se traga RuntimeError
import warnings

SOURCE = '''
def read_flag_broken() -> bool:
    try:
        raise RuntimeError("fallo de disco")
    finally:
        return False
'''

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    compile(SOURCE, "<broken>", "exec")
assert any(issubclass(w.category, SyntaxWarning) for w in caught), "sin SyntaxWarning"
namespace: dict[str, object] = {}
with warnings.catch_warnings():
    warnings.simplefilter("ignore")
    exec(SOURCE, namespace)  # noqa: S102 (demostración del defecto)
read_flag_broken = namespace["read_flag_broken"]
assert callable(read_flag_broken) and read_flag_broken() is False  # la excepción desapareció
```

## I/O atómico, bloqueo, rutas, tar+zstd

```python
# snippet: atomic_io.py
import fcntl
import io
import os
import stat
import tarfile
import tempfile
from collections.abc import Generator
from compression import zstd
from contextlib import contextmanager
from pathlib import Path
from typing import IO


def _fsync_directory(directory: Path) -> None:
    if os.name != "posix":
        return
    dir_fd = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)


def persist_file_atomically(target: Path, content: str, *, default_mode: int = 0o644) -> None:
    resolved = target.resolve()
    parent = resolved.parent
    parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(resolved.stat().st_mode) if resolved.exists() else default_mode
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=parent, prefix=f".{resolved.name}.", suffix=".tmp", delete=False
        ) as handle:
            temp_path = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temp_path, mode)
        os.replace(temp_path, resolved)
        _fsync_directory(parent)
    except BaseException:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
        raise


@contextmanager
def exclusive_lock(lock_file: Path) -> Generator[IO[str]]:
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    with lock_file.open(mode="a+", encoding="utf-8") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        try:
            yield stream
        finally:
            fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


class PathTraversalError(Exception):
    pass


def secure_child(base: Path, user_relative: str) -> Path:
    root = base.resolve()
    candidate = (root / user_relative).resolve()
    if not candidate.is_relative_to(root):
        raise PathTraversalError(f"denegado: {candidate}")
    return candidate


def roundtrip_tar_zst(files: dict[str, bytes], archive: Path, out: Path) -> None:
    with tarfile.open(archive, mode="w:zst") as tar:
        for name, payload in files.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(payload)
            tar.addfile(info, io.BytesIO(payload))
    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, mode="r:zst") as tar:
        tar.extractall(path=out, filter="data")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        cfg = base / "state.json"
        persist_file_atomically(cfg, '{"v": 1}\n', default_mode=0o640)
        assert stat.S_IMODE(cfg.stat().st_mode) == 0o640
        persist_file_atomically(cfg, '{"v": 2}\n')  # conserva 0o640, no 0o600
        assert stat.S_IMODE(cfg.stat().st_mode) == 0o640
        assert cfg.read_text(encoding="utf-8") == '{"v": 2}\n'

        with exclusive_lock(base / "state.lock"):
            copied = cfg.copy(base / "state.bak", preserve_metadata=True)
            moved = copied.move(base / "state.archived")
            assert moved.exists() and not copied.exists()

        assert Path("/srv/data") / "/etc/passwd" == Path("/etc/passwd")
        assert secure_child(base, "reports/2026.csv") == (base / "reports" / "2026.csv").resolve()
        for attack in ("../etc/passwd", "/etc/shadow"):
            try:
                secure_child(base, attack)
                raise AssertionError(attack)
            except PathTraversalError:
                pass

        payload = b"audit-event:ok:service=billing\n" * 150
        assert zstd.decompress(zstd.compress(payload, level=6)) == payload
        samples = [f'{{"event":"payment","id":"tx-{i:04d}"}}'.encode() for i in range(80)]
        d = zstd.train_dict(samples, 4096)
        c = zstd.ZstdCompressor(level=5, zstd_dict=d)
        packed = c.compress(samples[0]) + c.flush()
        assert zstd.ZstdDecompressor(zstd_dict=d).decompress(packed) == samples[0]

        roundtrip_tar_zst({"hello.txt": b"zstd-ok"}, base / "b.tar.zst", base / "unpacked")
        assert (base / "unpacked" / "hello.txt").read_bytes() == b"zstd-ok"
```

## Subprocess

El procesador de t-strings (SQL y HTML) está en [subprocess-sqlite-secretos.md](subprocess-sqlite-secretos.md#ejemplo-verificado-procesadores-de-t-strings).

```python
# snippet: shell_bad.py
# ❌ shell=True con entrada externa: el segundo comando se ejecuta (ruff S602)
import subprocess

username = "root; echo INJECTED"
out = subprocess.run(f"echo user={username}", shell=True, capture_output=True, text=True, encoding="utf-8")  # noqa: S602
assert "INJECTED" in out.stdout.splitlines()  # una línea propia: se ejecutó como comando
```

```python
# snippet: shell_ok.py
# ✅ argv en lista: la entrada es un solo argumento, con timeout y excepción de dominio encadenada
# (en producción usa la ruta absoluta del ejecutable o shutil.which; "echo" suelto es solo para la demostración)
import subprocess

username = "root; echo INJECTED"
try:
    done = subprocess.run(
        ["echo", f"user={username}"], shell=False, check=True, capture_output=True,
        text=True, encoding="utf-8", timeout=5.0,
    )
except subprocess.CalledProcessError as exc:
    raise LookupError(f"Usuario no encontrado: {username}") from exc
assert done.stdout.strip() == "user=root; echo INJECTED"
```

## YAML seguro (requiere `--with pyyaml`)

```python
# snippet: yaml_ok.py
import yaml


def parse_mapping(document: str) -> dict[str, object]:
    parsed: object = yaml.safe_load(document)
    if not isinstance(parsed, dict):
        raise TypeError(f"Se esperaba un mapeo en la raíz; recibido {type(parsed).__name__}")
    for key in parsed:
        if not isinstance(key, str):
            raise TypeError(f"Clave raíz no str: {type(key).__name__}")
    return parsed


assert parse_mapping("service: billing\nretries: 3\n") == {"service": "billing", "retries": 3}
for bad in ("", "- a\n- b\n", "42\n"):
    try:
        parse_mapping(bad)
        raise AssertionError(bad)
    except TypeError:
        pass
```

```python
# snippet: yaml_bad.py
# ❌ UnsafeLoader ejecuta código al cargar (S506); SQL con f-string es inyectable
import yaml

data = yaml.load("!!python/object/apply:builtins.len [[1, 2, 3]]", Loader=yaml.UnsafeLoader)  # noqa: S506
assert data == 3  # se invocó una función arbitraria durante la carga
user_id = "x' OR '1'='1"
sql = f"SELECT * FROM accounts WHERE id = '{user_id}'"  # ❌ el dato altera la gramática
assert "OR '1'='1" in sql
```

## SQLite WAL, UUIDv7 y secretos

```python
# snippet: sqlite_secrets.py
import hmac
import secrets
import sqlite3
import tempfile
import uuid
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path


@contextmanager
def open_sqlite_wal(db_path: Path, *, timeout: float = 10.0) -> Generator[sqlite3.Connection]:
    conn = sqlite3.connect(db_path, timeout=timeout, autocommit=True)  # kw-only desde 3.15
    with closing(conn):
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.autocommit = False
        yield conn


@dataclass(frozen=True, slots=True)
class SecretValue:
    _raw: str

    def reveal(self) -> str:
        return self._raw

    def matches(self, candidate: str) -> bool:
        return hmac.compare_digest(self._raw.encode("utf-8"), candidate.encode("utf-8"))

    def __repr__(self) -> str:
        return "SecretValue(<REDACTED>)"

    def __str__(self) -> str:
        return "<REDACTED>"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        with open_sqlite_wal(Path(tmp) / "events.db") as conn:
            mode = conn.execute("PRAGMA journal_mode;").fetchone()
            assert mode is not None and str(mode[0]).lower() == "wal"
            ids = [str(uuid.uuid7()) for _ in range(1000)]
            assert uuid.UUID(ids[0]).version == 7 and ids == sorted(ids)
            with conn:  # commit/rollback; el cierre lo hace closing()
                conn.execute("CREATE TABLE events (id TEXT PRIMARY KEY, kind TEXT NOT NULL)")
                conn.execute("INSERT INTO events VALUES (?, ?)", (ids[0], "created"))
        # Windows: cerrar antes de salir de TemporaryDirectory (aquí ya cerró closing())
    token = SecretValue(secrets.token_urlsafe(32))
    assert str(token) == "<REDACTED>" and token.reveal() not in repr(token)
    assert token.matches(token.reveal()) and not token.matches("wrong")
```

```python
# snippet: sqlite_bad.py
# ❌ WAL bajo autocommit=False falla; connect(path, 5.0) falla en >=3.15
import sqlite3
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp:
    conn = sqlite3.connect(Path(tmp) / "a.db", autocommit=False)  # transacción implícita abierta
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        raise AssertionError("WAL no debería cambiar dentro de una transacción")
    except sqlite3.OperationalError as exc:
        assert "wal mode from within a transaction" in str(exc)
    conn.close()
try:
    sqlite3.connect(":memory:", 5.0)  # type: ignore[misc]
    raise AssertionError("debió lanzar TypeError en 3.15")
except TypeError:
    pass
```
