# Subprocess, deserialización, SQLite y secretos

Detalle de R-29 y R-30. Versiones de paquetes verificadas en diciembre de 2026; confirma la versión actual antes de fijarla.

## Subprocess

- `subprocess.run(argv, shell=False, check=True, capture_output=True, text=True, encoding="utf-8", timeout=...)` con `argv` como lista. `shell=True` con entrada externa es inyección de comandos (`S602`).
- Traduce `TimeoutExpired` y `CalledProcessError` a excepciones de dominio con `from exc`.
- Servicios con secretos en el entorno: `env={...}` con lista blanca mínima (`PATH`, `LANG`). Los secretos no van en `argv` (se ven en `ps`).
- Ruta del ejecutable: absoluta o resuelta con `shutil.which`; `S603`/`S607` marcan lo contrario.

## Deserialización

- `eval`, `exec` y `pickle` sobre datos no confiables dan RCE (`__reduce__`; `S301`, `S307`). `pickle` solo en IPC entre procesos propios.
- YAML (PyYAML `6.0.5` al verificar): `yaml.safe_load()`, nunca `yaml.load` sin cargador ni `UnsafeLoader` (`S506`, Bandit `B506`). Luego `isinstance(raw, dict)` y, si procede, claves `str`.

## t-strings (PEP 750, `≥3.14`)

Un `t"..."` es un `string.templatelib.Template` con `strings` e `Interpolation` separados (un f-string los colapsa). Procesadores útiles:

- **SQL:** cada `Interpolation` pasa a placeholder (`?` en sqlite, `$1`, `$2` en PostgreSQL) y su valor a `params`. Un `format_spec` `ident` marca un identificador, que se valida con regex estricta antes de interpolarlo.
- **HTML:** `html.escape(format(convert(i.value, i.conversion), i.format_spec), quote=True)` por interpolación.
- **Comandos:** mantén el vector `list[str]` separado para `shell=False`.
- Un `Template` no es un `str`: un driver que reciba uno sin procesador falla; el procesador es obligatorio. Implementación verificada al final de este archivo.

## Supply chain

- Bloquea con hashes: `uv.lock`; exporta `pylock.toml` (PEP 751) si hace falta.
- Ventana de enfriamiento: `exclude-newer = "<fecha ISO>"` en `[tool.uv]` frente a paquetes recién comprometidos (fecha reciente; actualízala al renovar el lock).
- Auditoría en CI: `uv run pip-audit --strict --locked` (`pip-audit 2.10.0`) u `osv-scanner`.
- SBOM: `uv export --format cyclonedx1.5` (alineado con PEP 770). Atestaciones PEP 740 (sustituyen a las firmas PGP, retiradas por PEP 761).

## SQLite

- `≥3.15`: todo parámetro de `connect()` salvo `database` es keyword-only (`connect(path, 5.0)` lanza `TypeError`). Escribe `connect(path, timeout=10.0, autocommit=...)`, que funciona en 3.14 y 3.15.
- Patrón local de producción: `PRAGMA journal_mode=WAL`, `synchronous=NORMAL`, `foreign_keys=ON`, `busy_timeout=5000`.
- Orden: `connect(..., autocommit=True)` → pragmas → `conn.autocommit = False` (modo PEP 249). Con `autocommit=False` desde el inicio, el `PRAGMA journal_mode=WAL` falla dentro de la transacción implícita.
- `with conn:` = commit/rollback, no `close()`. Envuelve con `contextlib.closing(conn)` o `try/finally: conn.close()`.
- Parámetros siempre con `?` y tupla; los identificadores se validan aparte.

## UUID (RFC 9562, `≥3.14`)

| Función | Orden temporal | Uso |
|---|---|---|
| `uuid4()` | no | tokens opacos, claves sin índice B-tree secuencial |
| `uuid6()` | sí | migrar desde `uuid1` |
| `uuid7()` | sí, 48 bits de ms Unix | PK por defecto en PostgreSQL y SQLite |
| `uuid8()` | según diseño | IDs deterministas o por tenant/shard |

`uuid4` como PK fragmenta el B-tree (page splits, fallos de caché); `uuid7` inserta por el extremo derecho con los mismos 128 bits. La comparación lexicográfica de `str(uuid7())` sigue el orden de creación solo entre milisegundos distintos o con el contador monotónico de CPython: no lo uses como reloj.

## Secretos

- Nunca en código fuente, logs, excepciones ni `repr()`.
- Wrapper inmutable (`SecretValue`): `__repr__` y `__str__` devuelven `<REDACTED>`; `reveal()` solo en el punto de uso (cabecera HTTP, driver).
- Tokens: `secrets.token_urlsafe()` (CSPRNG del SO), nunca `random`. Comparación: `hmac.compare_digest(a.encode(), b.encode())`, no `==`.
- Archivos locales con secretos: modo `0o600` desde la creación (`os.open(..., 0o600)`), no con `chmod` posterior.

## Ejemplo verificado: procesadores de t-strings

Python 3.15.0, diciembre de 2026.

```python
# snippet: tstrings_security.py
import html
import re
import sqlite3
import subprocess
import sys
from contextlib import closing
from dataclasses import dataclass
from string.templatelib import Interpolation, Template, convert
from typing import Final, Literal

_IDENT: Final = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True, slots=True)
class ParameterizedSQL:
    statement: str
    params: tuple[object, ...]


def compile_sql(template: Template, *, dialect: Literal["qmark", "dollar"] = "qmark") -> ParameterizedSQL:
    parts: list[str] = []
    params: list[object] = []
    for item in template:
        if isinstance(item, str):
            parts.append(item)
        elif item.format_spec == "ident":
            if not isinstance(item.value, str) or not _IDENT.fullmatch(item.value):
                raise ValueError(f"Identificador SQL inválido: {item.value!r}")
            parts.append(item.value)
        else:
            params.append(item.value)
            parts.append("?" if dialect == "qmark" else f"${len(params)}")
    return ParameterizedSQL("".join(parts), tuple(params))


def account_lookup(account: str, *, table: str = "accounts", dialect: Literal["qmark", "dollar"] = "qmark") -> ParameterizedSQL:
    return compile_sql(t"SELECT id, balance FROM {table:ident} WHERE account_id = {account}", dialect=dialect)


def render_safe_html(template: Template) -> str:
    chunks: list[str] = []
    for item in template:
        if isinstance(item, Interpolation):
            chunks.append(html.escape(format(convert(item.value, item.conversion), item.format_spec), quote=True))
        else:
            chunks.append(item)
    return "".join(chunks)


def run_binary(executable: str, arguments: list[str], *, timeout: float = 15.0) -> str:
    try:
        done = subprocess.run(
            [executable, *arguments], shell=False, check=True, capture_output=True,
            text=True, encoding="utf-8", timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise TimeoutError(f"Tiempo agotado: {executable}") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"Fallo ({exc.returncode}): {exc.stderr.strip()}") from exc
    return done.stdout


if __name__ == "__main__":
    attack = "' OR '1'='1"
    q = account_lookup(attack)
    assert q.statement == "SELECT id, balance FROM accounts WHERE account_id = ?" and q.params == (attack,)
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.execute("CREATE TABLE accounts (id INTEGER, account_id TEXT, balance TEXT)")
        conn.execute("INSERT INTO accounts VALUES (1, 'acc-1', '100.00')")
        assert conn.execute(q.statement, q.params).fetchall() == []
    assert account_lookup("acc-1", dialect="dollar").statement.endswith("account_id = $1")
    try:
        account_lookup("x", table="accounts; DROP TABLE accounts")
        raise AssertionError("aceptó un identificador malicioso")
    except ValueError:
        pass
    name = '<script>alert("xss")</script>'
    rendered = render_safe_html(t"<p>{name}</p>")
    assert "&lt;script&gt;" in rendered and "<script>" not in rendered
    assert run_binary(sys.executable, ["-c", "print('safe-exec')"]).strip() == "safe-exec"
```

