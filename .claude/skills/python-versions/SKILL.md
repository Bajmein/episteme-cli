---
name: python-versions
description: "Qué Python declarar y cómo migrar: requires-python, target-version, EOL, novedades de 3.14 y 3.15 (t-strings, lazy import, frozendict, free-threading, JIT), deprecaciones y subir de 3.12/3.13. No cubre tipado (python-typing), pyproject y uv (python-architecture) ni concurrencia (python-concurrency)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# python-versions

Elige la versión mínima de Python de un proyecto, aplica las novedades de 3.14 y 3.15 y migra desde 3.12/3.13 con herramientas, no a mano.
Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-01** Al crear o tocar `pyproject.toml`: declara `requires-python` explícito y alinea `target-version` de ruff. Aplicaciones y scripts: `">=3.14"` (`">=3.15"` en proyectos nuevos que usen `lazy import`, `frozendict`, `sentinel` o `math.integer`). Librerías públicas: `">=3.12"` con `typing_extensions` como puente. Saca 3.10 (EOL desde octubre de 2026) de CI y producción: sin parches, los CVE quedan abiertos. Sube a `>=3.15` solo cuando todo el grafo tenga wheels `cp315` y no queden consumidores en 3.14; baja a `>=3.12` o `>=3.13` solo en librerías públicas.
- **R-02** Al instalar dependencias en desarrollo, CI o contenedores: versiona `uv.lock` (y exporta `pylock.toml`, PEP 751, si hay consumidores de otras herramientas) y corre `uv sync --frozen`. Motivo: builds reproducibles con hashes, sin deriva silenciosa.
- **R-03** En módulos nuevos con `requires-python >= 3.14`: no escribas `from __future__ import annotations` (PEP 563, deprecado en 3.14). Las anotaciones se evalúan de forma diferida por PEP 649/749; el import las vuelve `str` y rompe la introspección (Pydantic incluido). En 3.12/3.13 sigue haciendo falta.
- **R-04** Al migrar de 3.12/3.13 a 3.14/3.15 o al mantener la CI: corre la suite con `-W error::SyntaxWarning` (y tus propios warnings como error), pasa `sqlite3.connect()` a argumentos por nombre tras `database` (`≥3.15`) y cambia `PurePath.is_reserved()` por `ntpath.isreserved()` (`≥3.15`, removido). Motivo: PEP 765 y las rupturas de 3.15 se descubren antes de producción.
- **R-05** Para el JIT (`PYTHON_JIT=1`) y lo `[3.16 alpha]`: deja el JIT apagado salvo que un benchmark propio muestre ganancia neta, y nunca lo asumas en builds free-threaded. No uses sintaxis ni APIs de 3.16 alpha (`??`, `re` ampliado) en producción. El JIT sigue **[experimental]** en 3.14 y 3.15 y solo existe en el build con GIL.

## Decidir

| Situación | Decisión |
|---|---|
| Servicio, API, worker o CLI nuevos | `">=3.14"`; `">=3.15"` si las dependencias nativas ya publican `cp315` y usarás sus novedades |
| Script PEP 723 | `">=3.14"`; `">=3.15"` solo con `lazy import`, `frozendict`, `sentinel` o `math.integer` |
| Librería pública en PyPI | `">=3.12"` (`">=3.13"` si es nueva) + `typing_extensions` para PEP 728/747/800 |
| CPU-bound en Python puro con hilos | Probar `3.15t` tras auditar extensiones; si una no declara compatibilidad, el GIL se reactiva con `RuntimeWarning` |
| Latencia sensible y mucho bytecode | `PYTHON_JIT=1` **[experimental]** (`≥3.14`) solo tras medir; consume más memoria |
| Usas `asyncio.set_event_loop_policy` | `asyncio.Runner(loop_factory=...)` o `asyncio.run(..., loop_factory=...)` ya: las políticas se eliminan en 3.16 |
| Necesitas una novedad de 3.15 con base 3.14 | Alternativa de 3.14: `MappingProxyType`, `Enum` o objeto centinela, `math.*`, bucles; ver `references/ciclo-vida.md` |

Qué hay desde cada versión (confirma en `references/ciclo-vida.md` antes de usarlo en código con piso inferior):

- `≥3.13`: `@warnings.deprecated`, `TypeIs`, `ReadOnly`, defaults en `TypeVar`, `copy.replace()`.
- `≥3.14`: `annotationlib` (PEP 649/749), `t"..."` y `string.templatelib`, `compression.zstd`, `concurrent.interpreters`, `pdb -p`, `tarfile` con filtro `"data"` por defecto, `uuid6/7/8`, `functools.Placeholder`, `Path.copy()` y `Path.move()`, `map(strict=True)`, build free-threaded oficial (`3.14t`).
- `≥3.15`: `lazy import` solo a nivel de módulo, `frozendict`, `sentinel`, `math.integer`, `*` y `**` en comprensiones, UTF-8 por defecto, `profiling.sampling`, `TaskGroup.cancel()`, `TypedDict` cerrado y `TypeForm` en `typing`, `sys.abi_info`.
- `[3.16 alpha]`: `??` sin `??=`, `re` con conjuntos y `\p{...}`, `iter(stop_value=...)`, `memoryview` multidimensional. Fuera de producción.

Rama a elegir: 3.14 y 3.15 están en *bugfix* con binarios oficiales; 3.12 y 3.13 solo reciben parches de seguridad en código fuente; 3.11 muere en octubre de 2027. Fechas exactas en `references/ciclo-vida.md`.

## Gotchas

- Con `requires-python = ">=3.14"` sigue haciendo falta `encoding="utf-8"`: el modo UTF-8 por defecto (PEP 686) llega en `≥3.15` y se apaga con `PYTHONUTF8=0`. En 3.14 y Windows, omitirlo hereda la página ANSI y corrompe datos. Mantén `PLW1514` si soportas 3.14. Es regla preview: sin `--preview` (o `preview = true` con `explicit-preview-rules = true` en la configuración) ruff avisa de que no tiene efecto y da «All checks passed!».
- `exclude-newer` de uv anterior a la salida de `3.15.0` (9 de octubre de 2026) impide resolver wheels `cp315`/`cp315t` y fuerza compilar desde fuente.
- `-W error` global rompe la CI por deprecaciones ajenas: usa `-W error::SyntaxWarning` y `filterwarnings` en `pyproject.toml`, con las dependencias externas exentas.
- `DeprecationWarning` está silenciado fuera de `__main__`: sin filtros explícitos en la suite, las deprecaciones aparecen recién al subir de versión.
- `os.path.isreserved` solo existe en Windows (`posixpath` no lo define): para validar nombres reservados desde cualquier SO usa `ntpath.isreserved`.
- Leer `obj.__annotations__` o `getattr(obj, "__annotations__")` en 3.14 evalúa con `Format.VALUE` y falla con `NameError` ante referencias adelantadas. Usa `annotationlib.get_annotations(obj, format=Format.FORWARDREF)`.
- `int(x)` ya no cae en `__trunc__()` (`≥3.14`): implementa `__int__` o `__index__`. `bool(NotImplemented)` lanza `TypeError`: compara con `is NotImplemented`.
- `except A, B:` sin paréntesis (PEP 758, `≥3.14`) solo vale sin `as`; con `as` los paréntesis son obligatorios.
- `math.comb/factorial/gcd/isqrt/lcm/perm` son *soft-deprecated* en `≥3.15` hacia `math.integer`: siguen funcionando, sin fecha de remoción. No migres código con soporte de 3.14.
- `import profile` está deprecado en `≥3.15` (remoción en 3.17): usa `profiling.tracing` o `profiling.sampling`.
- Un `return`, `break` o `continue` dentro de `finally` descarta la excepción activa: `SyntaxWarning` en `≥3.14` y `B012` en ruff.
- En 3.14 el `forkserver` es el método por defecto de `multiprocessing` en POSIX: revisa código que dependía de `fork`.
- El tail-call interpreter es opt-in en 3.14 y por defecto solo en los binarios oficiales de Windows 64-bit de 3.15; no lo asumas en Linux.
- `lazy import` no admite `def`, `class`, `try` ni `import *` (`SyntaxError`); en 3.14 la alternativa es el import local con `TID253` activo.
- Las firmas PGP de CPython se discontinuaron en `≥3.14` (PEP 761): verifica con Sigstore y, en PyPI, con atestaciones (PEP 740).
- `InterpreterPoolExecutor` vive en `concurrent.futures`, no en `concurrent.interpreters`.

Auditoría base de versiones:

```bash
uv run ruff check --preview --select UP,B012,PLW1514 .
uv run ty check --python-version 3.14 .
python3.15 -W error::SyntaxWarning -m compileall -q src/
```

## Checklist

- **CR-VER-01** (CRITICAL) `pyproject.toml` y `uv run python --version`. Falla si falta `requires-python`, apunta a 3.10 (EOL) o contradice la política de las Reglas.
- **CR-VER-02** (CRITICAL) `uv sync --frozen --all-groups`. Falla si `uv.lock` falta o está desincronizado en una aplicación desplegable o en la CI.
- **CR-VER-03** (WARNING) `rg 'from __future__ import annotations' src/`. Falla si hay un hit en código nuevo con `requires-python >= 3.14` sin justificar compatibilidad.
- **CR-VER-04** (CRITICAL) `python3.15 -W error::SyntaxWarning -W error::DeprecationWarning -m pytest`. Los `filterwarnings` de la configuración de pytest se aplican después de `-W` y ganan: exime ahí (`ignore::DeprecationWarning:<módulo>`) las deprecaciones de dependencias ajenas. Falla con `sqlite3.connect()` posicional tras `database`, `PurePath.is_reserved()` o políticas de event loop de `asyncio`.
- **CR-VER-05** (WARNING) Revisar `Dockerfile`, CI y código. Falla si `PYTHON_JIT=1` está activo sin benchmark documentado o en un build free-threaded, o si hay sintaxis `[3.16 alpha]` en la rama de producción.

## Referencias

- [references/ciclo-vida.md](references/ciclo-vida.md): ramas, fechas de EOL, matriz de novedades 3.13 a 3.16 con su versión mínima y alternativas para 3.14, y tabla de deprecaciones y remociones. Ábrelo al decidir `requires-python` o al dudar si algo existe en una versión.
- [references/migracion.md](references/migracion.md): secuencia de migración de 3.12/3.13 a 3.14/3.15/3.15t y comandos de auditoría, con las versiones de herramientas verificadas. Ábrelo al planear o ejecutar la subida.
- [references/ejemplos.md](references/ejemplos.md): auditor AST de migración, sonda del runtime y contraste ❌/✅ de `sqlite3` y rutas reservadas. Ábrelo para copiar código.

## Skills hermanas

- `python-typing`: `annotationlib`, `TypedDict(closed=True)`, `TypeForm`, `ty` y sintaxis PEP 695/696.
- `python-architecture`: `pyproject.toml`, uv, `uv.lock`, `exclude-newer` y publicación.
- `python-concurrency`: free-threading, subintérpretes, `TaskGroup` y `forkserver`.
- `python-errors-security`: `encoding="utf-8"`, I/O atómico, `tarfile` y `t-strings` contra inyección.
