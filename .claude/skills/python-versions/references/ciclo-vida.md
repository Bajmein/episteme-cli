# Ciclo de vida, novedades y deprecaciones

Verificado en diciembre de 2026 (21 de diciembre). Confirma las versiones y fechas actuales en python.org antes de fijar un piso.

## Ramas (PEP 602: un lanzamiento cada octubre, cinco años de soporte)

Dos años en *bugfix* (binarios oficiales aproximadamente bimestrales) y tres en *security* (parches críticos solo como código fuente: compilar o depender de terceros).

| Rama | Último parche | Fase | EOL | Nota |
|---|---|---|---|---|
| 3.16 | `3.16.0a3` (2026-12-15) | **[3.16 alpha]** | 2032-10 | Feature freeze 2027-05-04, final 2027-10-05. Solo experimentación |
| 3.15 | `3.15.3` (2026-12-08) | Bugfix | 2031-10 | Final 2026-10-09; parches planeados hasta `3.15.14` (oct. 2028) |
| 3.14 | `3.14.11` (2026-12-08) | Bugfix | 2030-10 | Final 2025-10-07; base conservadora recomendada |
| 3.13 | `3.13.18` (oct. 2026, sin verificar) | Security | 2029-10 | Sin binarios oficiales nuevos |
| 3.12 | `3.12.16` (2026-10-25) | Security | 2028-10 | Piso aceptable para librerías abiertas activas |
| 3.11 | `3.11.18` (2026-10-25) | Security | 2027-10 | No iniciar proyectos aquí |
| 3.10 | `3.10.22` (final) | **EOL** | 2026-10-01 | Retirar de CI y producción |

El Steering Council rechazó la PEP 2026 (CalVer `3.26`) en febrero de 2025: la numeración sigue siendo `3.x`.

## Política de `requires-python` por artefacto

| Artefacto | Valor | Motivo |
|---|---|---|
| Aplicaciones, APIs, workers, microservicios | `">=3.14"` (`">=3.15"` en proyectos nuevos) | Rama en *bugfix*, PEP 649 nativa, `t-strings`, `compression.zstd`, wheels abundantes |
| Scripts PEP 723 | `">=3.14"` (`">=3.15"` con `lazy import`, `frozendict`, `sentinel` o `math.integer`) | uv aprovisiona el intérprete exacto de la cabecera |
| Librerías y SDK públicos | `">=3.12"` (`">=3.13"` si son nuevas) | Los consumidores en ramas *security* siguen pudiendo adoptarlas; `typing_extensions>=4.16.0` cubre PEP 728/747/800 |

Con base 3.14, el factor decisivo para pasar a `>=3.15` es que todo el grafo tenga wheels estables `cp315`.

## Novedades y su verificación

| Funcionalidad | PEP | Desde | Efecto práctico | Regla de ruff o ty |
|---|---|---|---|---|
| Defaults en parámetros de tipo | 696 | 3.13 | `class Box[T = object]:` | `UP043` (quita argumentos por defecto redundantes); `UP046` y `UP047` para PEP 695 |
| `TypeIs` | 742 | 3.13 | Estrecha `if` y `else` | nativo en ty |
| `ReadOnly` en `TypedDict` | 705 | 3.13 | Claves inmutables | ty |
| `@warnings.deprecated` | 702 | 3.13 | Aviso en runtime y estático | regla `deprecated` de ty |
| `copy.replace()` y `__replace__` | | 3.13 | Copia con cambios en dataclasses, namedtuples y `datetime` | |
| Anotaciones diferidas y `annotationlib` | 649/749 | 3.14 | Evaluación bajo demanda; deprecia el `__future__` de anotaciones | `UP037` |
| `t"..."` y `string.templatelib` | 750 | 3.14 | `Template` inmutable en vez de `str` | reglas `S` |
| `except A, B:` sin paréntesis | 758 | 3.14 | Sin `as` | `ruff format` con `target-version = "py314"` |
| `SyntaxWarning` en `finally` | 765 | 3.14 | `return`/`break`/`continue` descartan excepciones | `B012`, `-We` |
| Free-threaded oficial (`3.14t`) | 779/703 | 3.14 | Sin GIL; `-X context_aware_warnings` por defecto | auditar estado mutable compartido |
| `concurrent.interpreters` | 734 | 3.14 | Subintérpretes e `InterpreterPoolExecutor` | |
| `compression.zstd` | 784 | 3.14 | Integrado con `tarfile` y `zipfile` | preferir sobre bindings externos |
| `pdb -p <PID>` | 768 | 3.14 | Depuración remota segura | |
| `functools.Placeholder`, `Path.copy()` y `.move()`, `uuid6/7/8`, `map(strict=True)` | | 3.14 | Parciales posicionales, copia nativa, UUID RFC 9562 | `PTH`, `B905` |
| Filtro `"data"` en `tarfile`; `forkserver` en POSIX | 706 | 3.14 | Bloquea symlinks y rutas peligrosas; evita deadlocks de `fork` | `S202` |
| `lazy import` | 810 | 3.15 | Soft keyword de módulo; también `-X lazy_imports=all` | ruff reciente, ty |
| UTF-8 por defecto en todos los SO | 686 | 3.15 | Se apaga con `PYTHONUTF8=0` | mantener `PLW1514` si soportas 3.14 |
| `*` y `**` en comprensiones | 798 | 3.15 | `[*xs for xs in nested]`, `{**d for d in dicts}` | |
| `frozendict` | 814 | 3.15 | Mapeo inmutable en C, hashable si sus valores lo son | `B006` lo admite como default |
| `sentinel(name, /, *, repr=None)` | 661 | 3.15 | Centinelas únicos y tipables | `Literal[UNSET]` en ty |
| `math.integer` | 791 | 3.15 | `comb`, `factorial`, `gcd`, `isqrt`, `lcm`, `perm` | importar de `math.integer` |
| Paquete `profiling` y Tachyon | 799 | 3.15 | `profiling.tracing` (`cProfile`) y `profiling.sampling` (PID, flamegraphs, `--async-aware`) | |
| `TypedDict` cerrado, `TypeForm`, `@disjoint_base` | 728/747/800 | 3.15 | En `typing`; en 3.14 por `typing_extensions>=4.16.0` | ty |
| `asyncio.TaskGroup.cancel()` | | 3.15 | Cancela el resto del grupo | |
| ABI `abi3t`, `PyBytesWriter`, C-API segura, frame pointers | 782/788/793/803/820/831 | 3.15 | Extensiones duales GIL y free-threaded | matriz CI multi-ABI |

Alternativas con base 3.14: `frozendict` por `MappingProxyType`; `sentinel` por `Enum` o un objeto centinela único; `math.integer` por `math.*`; `lazy import` por import local con `TID253`; Tachyon por `py-spy`, `scalene` o `cProfile`; `TaskGroup.cancel()` por una excepción de control dedicada o `anyio.CancelScope`; unpacking en comprensiones por bucles o generadores.

## Deprecaciones y remociones

| Constructo | Cambio | Sustitución | Detalle |
|---|---|---|---|
| `from __future__ import annotations` | Deprecado `≥3.14`; remoción tras el EOL de 3.13 (2029) | Quitar el import; PEP 649/749 y `annotationlib` | Vuelve las anotaciones `str` y penaliza a Pydantic |
| `obj.__annotations__` crudo | Semántica perezosa `≥3.14` | `annotationlib.get_annotations(obj, format=Format.FORWARDREF)` | `Format.VALUE` implícito falla con `NameError` |
| `bool(NotImplemented)` | **Removido** `≥3.14` (`TypeError`) | `res is NotImplemented` | Cierra la deprecación de 3.9 |
| `int(x)` vía `__trunc__()` | **Removido** `≥3.14` | `__int__`, `__index__` o `math.trunc(x)` | |
| Salto fuera de `finally` | `SyntaxWarning` `≥3.14` | Extraer el flujo fuera del `finally` | `B012` y `-We` |
| Firmas PGP de CPython (PEP 761) | Discontinuadas `≥3.14` | Sigstore y atestaciones PyPI (PEP 740) | Actualizar scripts de verificación |
| `sqlite3.connect()` con posicionales tras `database` | **Ruptura** `≥3.15` (`TypeError`) | `timeout=`, `isolation_level=`, etc. por nombre | `create_function()` y `create_aggregate()`: los 3 primeros argumentos pasan a solo posicionales |
| `PurePath.is_reserved()` | **Removido** `≥3.15` | `os.path.isreserved()` (Windows) o `ntpath.isreserved()` | `posixpath` no lo define |
| Módulo `profile` | Deprecado `≥3.15`; remoción en 3.17 | `profiling.tracing` o `profiling.sampling` | |
| `math.comb/factorial/gcd/isqrt/lcm/perm` | *Soft-deprecated* `≥3.15` | `from math import integer` | Siguen funcionando, sin fecha |
| `PyGILState_Ensure()` y `PyGILState_Release()` | *Soft-deprecated* `≥3.15` | `PyInterpreterGuard`, `PyInterpreterView`, `PyThreadState_Ensure*` | Evita carreras al finalizar el intérprete |
| `PyBytes_FromStringAndSize(NULL, n)` y `_PyBytes_Resize()` | *Soft-deprecated* `≥3.15` | `PyBytesWriter` | |
| `PySys_ResetWarnOptions()` y `PyConfig.bytes_warning` | Removido o deprecado `≥3.15` | `PyConfig` moderno (`bytes_warning` sale en 3.17) | Afecta a quienes embeben CPython |
| `asyncio.set_event_loop_policy` y la API de políticas | Deprecado `≥3.14`; **remoción en 3.16** | `asyncio.Runner(loop_factory=...)` o `asyncio.run(..., loop_factory=...)` | `get_event_loop_policy` y `AbstractEventLoopPolicy` también |

Además, 3.14 y 3.15 completaron purgas programadas en `argparse`, `ast`, `asyncio`, `collections.abc`, `ctypes`, `datetime`, `email`, `glob`, `http.server`, `importlib`, `itertools`, `pathlib`, `pkgutil`, `platform`, `pty`, `sqlite3`, `sysconfig`, `threading`, `types`, `typing`, `urllib`, `wave` y `zipimport`.

## Rendimiento del runtime

| Modo | Disponible | Estado | Beneficio | Restricción |
|---|---|---|---|---|
| Intérprete estándar con especialización adaptativa | 3.14, 3.15 | Estable | Arranque rápido | Paralelismo CPU limitado por el GIL |
| Intérprete *tail-calling* | Opt-in en 3.14; por defecto en Windows 64-bit de 3.15 | Estable | ~3 a 5 % en `pyperformance` | Clang 19+ o MSVC 2026 |
| JIT *copy-and-patch* (`PYTHON_JIT=1`) | Binarios oficiales de macOS y Windows, o `--enable-experimental-jit` | **[experimental]** | En 3.15: +7 a 8 % (x86-64 Linux), +11 a 12 % (AArch64 macOS) | Solo build con GIL; scripts cortos o cargas en C pueden no ganar |
| Free-threaded (`3.14t`, `3.15t`) | Oficial `≥3.14`; por defecto en el instalador de macOS de 3.15 | Oficial, **[opt-in]** en Linux y Docker | Escala multihilo en CPU-bound | Extensiones con `Py_MOD_GIL_NOT_USED` o `abi3t`; si no, el GIL se reactiva y emite `RuntimeWarning`; penalización monohilo de un dígito porcentual |

Con `3.15t` verifica `sys._is_gil_enabled() is False` tras importar todas las dependencias. `sys.abi_info.free_threaded` existe desde 3.15.

## Horizonte 3.16 [3.16 alpha]

`??` (PEP 824, sin `??=`), `re` con conjuntos anidados, operaciones de conjuntos y `\p{...}`, `uuid4`/`uuid7` en C, `iter()` y `aiter()` con `stop_value` y `stop_exception`, `memoryview` multidimensional, `ssl` con ECH. Remueve las políticas de event loop de `asyncio`. Sin uso en producción hasta octubre de 2027.
