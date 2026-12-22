---
name: python-errors-security
description: "Excepciones, escritura atómica de archivos, path traversal, tar, subprocess, YAML/pickle, SQL parametrizado, SQLite WAL, secretos y UUIDv7 en Python 3.14/3.15. Úsala al capturar errores, escribir estado, lanzar comandos o guardar tokens. No cubre asyncio (python-concurrency) ni logs (python-services)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# python-errors-security

Errores, I/O robusto y seguridad en las fronteras (disco, SQL, subprocesos, deserialización, secretos) para Python `≥3.14`.
Separa fallos esperados de dominio de fallos de infraestructura; nunca confíes en bytes, rutas ni entradas externas sin validar.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-26 Excepciones.** Captura tipos concretos; nunca `except:` ni `except Exception: pass`. Si capturas `BaseException` (o `except:`), relanza. Añade contexto sin cambiar el tipo con `exc.add_note(...)` (`≥3.11`) y relanza con `raise`. Traduce con `raise DomainError(...) from err` (causa interna) o `from None` (frontera pública que filtraría credenciales o rutas). Varios fallos a la vez: `ExceptionGroup` + `except*`. `except A, B:` sin paréntesis (`≥3.14`, PEP 758) solo si no hay `as`; con `as err` siguen siendo obligatorios. Motivo: preservar la causa; `except:` y `except BaseException` tragan `KeyboardInterrupt`, `SystemExit` y `CancelledError` (`except Exception` no).
- **R-27 Estado en disco.** Escribe en temporal del mismo directorio → `flush` + `os.fsync` → `os.chmod` → `os.replace` → `os.fsync` del directorio padre (POSIX). Motivo: sin cortes a medias, sin perder permisos ni la entrada de directorio. Texto: `encoding="utf-8"` explícito en toda apertura (`PLW1514`). En `≥3.15` UTF-8 es el valor por defecto (PEP 686); en 3.14 se hereda el locale.
- **R-28 Rutas y archivos.** Ruta con entrada de usuario: `.resolve()` en ambos extremos y `is_relative_to(root)`. `tarfile.extractall(..., filter="data")` explícito (PEP 706; en `≥3.14` ya es el valor por defecto). Compresión Zstandard: `compression.zstd` (`≥3.14`, PEP 784) en vez de paquetes externos.
- **R-29 Inyección y deserialización.** `subprocess.run(argv_list, shell=False, check=True, timeout=...)`; `yaml.safe_load` + `isinstance(raw, dict)`; nada de `eval`/`exec`/`pickle` sobre datos externos (`pickle` solo en IPC entre procesos propios); SQL y HTML parametrizados o con procesadores de t-strings (`≥3.14`, PEP 750).
- **R-30 Secretos, SQLite, claves.** Secretos redactados en `__repr__`, logs y excepciones; tokens con `secrets`, comparación con `hmac.compare_digest`. `sqlite3.connect(path, timeout=..., autocommit=...)` siempre con argumentos con nombre (`≥3.15` lo exige). Claves primarias ordenables: `uuid.uuid7()` (`≥3.14`).

## Decidir

| Situación | Usa | Motivo |
|---|---|---|
| Fallo esperado de negocio en ruta frecuente | `Result[T, E]` (`Ok`/`Err` frozen + `match`) | El error queda en la firma |
| Fallo técnico (DB, HTTP, disco) | `AppError` con `code` estable, `from exc` / `from None` | Desacopla dominio y SDK |
| Sobrescribir config o estado crítico | protocolo atómico de R-27 | Atomicidad, durabilidad, permisos |
| Varios procesos escriben el mismo archivo (POSIX) | `fcntl.flock(LOCK_EX)` | Cooperativo; en Windows, `filelock` |
| Logs, backups, IPC comprimidos (`≥3.14`) | `compression.zstd` (+ `train_dict` si son payloads pequeños y repetitivos) | Sin dependencias C |
| SQL, HTML o comandos con datos externos | placeholders o procesador de t-strings | Gramática estática separada de los datos |
| SQLite local concurrente | `autocommit=True` → pragmas WAL → `autocommit=False`, con `closing()` | Ver Gotchas |
| PK ordenable en PostgreSQL/SQLite | `uuid.uuid7()` | `uuid4` fragmenta el B-tree |
| `uuid8` / `uuid6` | `uuid8` para IDs por tenant o shard; `uuid6` solo al migrar desde `uuid1` | |
| Credencial en memoria | wrapper `SecretValue` con `reveal()` explícito | Sin fugas en tracebacks |

Recomendación por defecto (cámbiala según la matriz de plataformas): omitir `encoding` es WARNING; sube a CRITICAL si el proyecto corre en Windows con `requires-python = ">=3.14"`.

## Gotchas

- `return`, `break` o `continue` en `finally` silencian la excepción en vuelo: `SyntaxWarning` en `≥3.14` (PEP 765), ruff `B012`. Deja `finally` solo para limpieza.
- `Path("/srv/app") / "/etc/shadow"` devuelve `/etc/shadow`: un segmento absoluto descarta el prefijo.
- `NamedTemporaryFile` crea en `0o600`: sobrescribir un archivo compartido sin `os.chmod` previo le quita los permisos. Y sin `fsync` del directorio, un corte puede perder el enlace tras `os.replace`.
- `Path.copy()` no copia permisos ni fechas salvo `preserve_metadata=True`; `Path.move()` solo es atómico dentro del mismo sistema de archivos.
- `with conn:` en `sqlite3` hace commit o rollback, **no cierra**: usa `contextlib.closing(conn)`.
- `PRAGMA journal_mode=WAL` con `autocommit=False` falla («cannot change into wal mode from within a transaction»): conecta con `autocommit=True`, aplica los pragmas y luego `conn.autocommit = False`.
- `sqlite3.connect(db, 5.0)` lanza `TypeError` en `≥3.15` (kw-only); los tres primeros parámetros de `create_function()` y `create_aggregate()` pasan a positional-only.
- `yaml.safe_load` devuelve `None`, `list`, `int` o `str` con documentos válidos: valida la raíz antes de indexar.
- `assert` desaparece con `python -O`: nunca para validar entradas, autorización o invariantes de seguridad (`S101`).
- `except Exception` no atrapa `KeyboardInterrupt`, `SystemExit` ni `CancelledError` (heredan de `BaseException`); `except:` y `except BaseException` sí: relanza siempre.
- No mezcles `except` y `except*` en el mismo `try` (`SyntaxError`).
- `subprocess` en servicios con secretos en el entorno: pasa `env` explícito con lista blanca (`PATH`, `LANG`...); nunca secretos en `argv`.
- `UnsafeLoader`, `yaml.load` sin `Loader` y `!!python/object` ejecutan código al cargar: solo `safe_load`.
- Identificadores SQL (tabla, columna) no se parametrizan con `?`: valida contra lista blanca o regex antes de interpolarlos.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-ERR-01 | CRITICAL | `uv run ruff check --select E722,BLE001,S110` | `except:` desnudo (traga `CancelledError`/`KeyboardInterrupt`), o `except Exception`/`except BaseException` con `pass` que silencia fallos reales |
| CR-ERR-02 | WARNING | `uv run ruff check --select B904` | `raise` dentro de `except` sin `from err` (o `from None` intencionado) |
| CR-ERR-03 | WARNING | revisión de concurrencia | `except Exception` alrededor de `TaskGroup` donde llegan `ExceptionGroup` que piden `except*` |
| CR-IO-01 | CRITICAL | revisión de persistencia local | `write_text` u `open("w")` directos sobre estado o config, sin protocolo atómico completo |
| CR-IO-02 | WARNING | `uv run ruff check --preview --select PLW1514`; `python -X warn_default_encoding` | apertura de texto sin `encoding="utf-8"` con `>=3.14`; CRITICAL si la matriz incluye Windows |
| CR-IO-03 | CRITICAL | revisión de rutas y `tar` | `base / user_input` sin `.resolve()` + `is_relative_to`, o `extractall()` sin `filter="data"` |
| CR-IO-04 | WARNING | revisión SQLite | `connect()` sin `autocommit` explícito ni `closing()`, o WAL activado dentro de una transacción |
| CR-SEC-01 | CRITICAL | `uv run ruff check --select S602,S603`; `uv run bandit -c pyproject.toml -r src/`; revisión manual: `timeout=` en cada `subprocess.run` | `shell=True` sobre entrada externa (lo detectan las herramientas); `subprocess` sin `timeout` (solo revisión manual: ninguna regla lo marca) |
| CR-SEC-02 | CRITICAL | `uv run ruff check --select S301,S307,S506`; `uv run bandit -r src/` | `eval`/`exec`/`pickle.loads`/`yaml.load` sin `SafeLoader` sobre datos no confiables, o `safe_load` sin `isinstance(raw, dict)` |
| CR-SEC-03 | CRITICAL | revisión de SQL y HTML | SQL o HTML con f-strings o concatenación sobre datos externos |
| CR-SEC-04 | CRITICAL | `uv run pip-audit --strict --locked` | vulnerabilidad conocida en el lock sin mitigación ni actualización |
| CR-SEC-05 | CRITICAL | revisión de secretos y auth | secreto en `__repr__`, logs o argv; token comparado con `==`; `random` en vez de `secrets` |

Pasada rápida: `uv run ruff check --preview --select S,B,PLW1514,E722 src/` y `python -W error::SyntaxWarning -X warn_default_encoding -m pytest`.

`PLW1514` es regla en preview y con `target-version = "py315"` ruff no la emite (UTF-8 ya es el valor por defecto): con target 3.15 no avisa aunque falte `encoding`.

## Referencias

- [references/errores-io.md](references/errores-io.md): jerarquía `AppError`, `Result`, `ExceptionGroup`, escritura atómica, bloqueos, rutas, `tar`, `compression.zstd`. Ábrelo al diseñar errores o tocar disco.
- [references/subprocess-sqlite-secretos.md](references/subprocess-sqlite-secretos.md): subprocess, deserialización, t-strings, supply chain, SQLite WAL, UUID, secretos. Ábrelo al lanzar comandos, parsear datos externos o persistir.
- [references/ejemplos.md](references/ejemplos.md): snippets verificados y contrastes ❌/✅ (errores, I/O atómico, subprocess, YAML, SQLite, secretos). Ábrelo para copiar una implementación; el procesador de t-strings está en el otro archivo.

## Skills hermanas

- `python-concurrency`: `TaskGroup`, cancelación y `ExceptionGroup` en asyncio.
- `python-services`: logs, trazas y SQLAlchemy.
- `python-architecture`: `uv`, `pyproject.toml` y publicación.
- `python-testing`: pytest, CI y cobertura de estas comprobaciones.
