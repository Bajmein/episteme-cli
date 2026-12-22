# Errores e I/O robusto

Detalle de R-26, R-27 y R-28. Python `≥3.14` salvo indicación.

## Jerarquía de excepciones

- Raíz única `AppError(Exception)` con `code: str` estable; subclases por causa (`EntityNotFoundError`, `InfrastructureUnavailableError`).
- Las excepciones técnicas (`sqlite3.OperationalError`, `OSError`, `httpx.TimeoutException`) no cruzan capas: se traducen en la frontera.
- Interno: `raise InfrastructureUnavailableError(...) from exc` deja la causa en `__cause__`.
- Público (API externa, CLI): `raise AppError(...) from None` (`__suppress_context__ = True`) si la causa puede filtrar credenciales, cadenas de conexión o rutas privadas.
- `exc.add_note("account_id=...")` añade contexto forense sin cambiar el tipo.

## PEP 758 y PEP 765

- `except ConnectionResetError, TimeoutError, BrokenPipeError:` es válido en `≥3.14` solo sin `as`. También vale para `except*`.
- Con `as err` hacen falta paréntesis: `except (ValueError, KeyError) as err:`.
- `return`/`break`/`continue` dentro de `finally` emite `SyntaxWarning` en tiempo de compilación (PEP 765) y ruff lo marca con `B012`. Para convertirlo en error: `python -W error::SyntaxWarning`.

## Result[T, E]

Para fallos previstos de negocio (validación, reglas fiscales, saldo insuficiente) en rutas frecuentes:

- `@dataclass(frozen=True, slots=True) class Ok[T]` y `Err[E]`; `type Result[T, E] = Ok[T] | Err[E]` (PEP 695).
- El llamador cubre ambos casos con `match`/`case`.
- Dinero con `Decimal`, validando `is_finite()` y rangos antes de operar.
- No lo uses para fallos de infraestructura: esos son excepciones.

## ExceptionGroup y except*

- Varias ramas concurrentes pueden fallar a la vez (`asyncio.TaskGroup`): `except* ValueError as g:` trata cada subtipo sin abortar los demás; `g.exceptions` lista sus miembros.
- Un `try` no mezcla `except` y `except*`.
- Un `except Exception` alrededor de un `TaskGroup` no filtra por subtipo: el grupo entero cae en él.

## Escritura atómica durable

Cinco pasos, en este orden:

1. Temporal en el **mismo directorio** del destino (mismo sistema de archivos), con `delete=False`.
2. Escribir, `flush()`, `os.fsync(fd)`.
3. `os.chmod(tmp, modo)`: conserva el modo del destino si existe (`stat.S_IMODE(st_mode)`), si no un `default_mode` (`0o644`). `NamedTemporaryFile` crea siempre en `0o600`.
4. `os.replace(tmp, destino)`.
5. POSIX: `os.open(dir, os.O_RDONLY)` + `os.fsync(dir_fd)` + `os.close`. En Windows se omite.

Si algo falla (`except BaseException`), borra el temporal y relanza. Implementación verificada: `persist_file_atomically` en [ejemplos.md](ejemplos.md).

## Bloqueos entre procesos

- `fcntl.flock(fd, fcntl.LOCK_EX)` coordina escritores de un mismo archivo de estado o caché; libera con `LOCK_UN` en `finally`.
- Es cooperativo (solo frena a quien también lo pide) y solo POSIX. Multiplataforma: `filelock` o `msvcrt.locking`.
- Abre el archivo de lock con `mode="a+"` y `encoding="utf-8"`.

## Rutas y pathlib

- `base / user_input` no confina: `Path("/srv/data") / "/etc/passwd"` es `/etc/passwd`, y `../` sube.
- Confinar: `root = base.resolve()`; `candidate = (root / user_input).resolve()`; `candidate.is_relative_to(root)` o error de dominio.
- `resolve()` sigue enlaces simbólicos: un symlink dentro de `root` que apunta fuera queda rechazado, que es lo deseado.
- `Path.copy()` y `Path.move()` (`≥3.14`): `copy` omite permisos y fechas salvo `preserve_metadata=True`; `move` entre particiones copia y borra el origen (no es atómico).

## Codificación

- `≥3.15`: UTF-8 por defecto en todos los sistemas (PEP 686; se anula con `PYTHONUTF8=0` o `-X utf8=0`).
- `3.14`: omitir `encoding` hereda el locale; en Windows con páginas ANSI corrompe datos. Escribe `encoding="utf-8"` siempre (`PLW1514`, regla en preview: `ruff check --preview`; con target 3.15 no avisa; en runtime `-X warn_default_encoding`).
- Escribe con `newline=""` si el formato exige saltos de línea exactos.

## tar y compression.zstd

- PEP 706: desde `3.14` `extractall()` usa `filter="data"` (bloquea rutas absolutas, `../`, dispositivos y enlaces fuera del destino). Decláralo igual: sirve de defensa en profundidad y se lee sin conocer la versión.
- `compression.zstd` (PEP 784) en la biblioteca estándar: `zstd.compress(data, level=)`/`decompress`, `zstd.open(path, "wb")`, `ZstdCompressor`/`ZstdDecompressor`, `zstd.train_dict(samples, size)` para payloads pequeños y repetitivos (eventos JSON, telemetría), y `tarfile` con `mode="w:zst"` / `"r:zst"`.
- Un diccionario entrenado hay que guardarlo y versionarlo junto a los datos: sin él no se descomprime.
