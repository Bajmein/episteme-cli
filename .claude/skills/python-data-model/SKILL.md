---
name: python-data-model
description: "Objetos, copias (copy.replace, frozendict), recursos (with, ExitStack, memoryview, finally), iteradores (zip/map strict, doble pasada), Decimal para dinero y datetime con zona horaria en Python 3.14/3.15. No cubre firmas ni dataclass (python-functions-classes), tipos (python-typing) ni t-strings en SQL (python-errors-security)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# python-data-model

Modelo de objetos y datos de CPython: identidad, copias, inmutabilidad, recursos, iteradores, aritmética exacta y fechas.
Línea base 3.14; lo de 3.15 va marcado con `≥3.15`.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-06** Dinero, impuestos o tasas: `Decimal` construido desde `str` o `int`, con redondeo explícito (`ROUND_HALF_EVEN` o el de la norma contable). Nunca `float`: errores acumulativos (`0.1 + 0.2 != 0.3`) y `Decimal(0.1)` hereda el error binario. Enteros exactos grandes (> 2^53): `math.integer` (`≥3.15`, PEP 791: `isqrt`, `gcd`, `lcm`, `comb`, `perm`, `factorial`) en vez de `int(math.sqrt(n))`.
- **R-07** Número dinámico de recursos: `contextlib.ExitStack` / `AsyncExitStack`; limpiezas con `stack.callback(fn, arg)`, no con `lambda` en un bucle. Vista sobre un buffer mutable: `with memoryview(buf) as view:`. Motivo: liberación LIFO determinista y evitar `BufferError` al redimensionar el `bytearray`.
- **R-08** Prohibido `return`, `break` o `continue` que salgan de un `finally` (ruff `B012`). En `≥3.14` (PEP 765) es `SyntaxWarning`: traga la excepción en vuelo, incluidos `KeyboardInterrupt` y `CancelledError`.
- **R-09** Iterar en paralelo: `zip(..., strict=True)` y `map(..., strict=True)` (`≥3.14`) si las longitudes deben coincidir (ruff `B905`). Función que recorre los datos más de una vez o pide `len()`: anota `Sequence[T]` o `Collection[T]`, no `Iterable[T]`.
- **R-10** Fechas: solo `datetime` con zona (`datetime.now(UTC)`, `ZoneInfo`); guarda y cambia en UTC, convierte en la capa de presentación (ruff `DTZ`). Estado compartido o configuración global: estructuras inmutables (`frozendict` `≥3.15`, `tuple`, `frozenset`).

## Decidir

Elige por la columna «Situación»; los motivos completos están en `references/`.

| Situación | Usa | Motivo |
|---|---|---|
| Mapeo inmutable hashable (clave de `@lru_cache`, compartido entre hilos) | `frozendict(data)` `≥3.15`; en 3.14 `MappingProxyType(dict(data))` (solo lectura, no hashable) o `tuple(sorted(data.items()))` (hashable) | `frozendict` es O(1), cachea el hash y no hereda de `dict`; en 3.14 no hay tipo C hashable equivalente |
| Copia de un objeto inmutable cambiando campos | `copy.replace(obj, campo=v)` `≥3.13` | Sin recursión de `deepcopy`; vale para `dataclass`, `namedtuple`, `NamedTuple` y `datetime` |
| Rebanar o parsear binario grande sin copiar | `memoryview(buf)` + `struct.unpack_from(fmt, view, off)` | Zero-copy por buffer protocol |
| Aplanar anidados en O(1) | `(*xs for xs in nested)` `≥3.15` (PEP 798) o `itertools.chain.from_iterable` | Ambos son perezosos |
| Lotes de tamaño fijo | `itertools.batched(it, n, strict=True)` (`strict` `≥3.13`) | `ValueError` ante lote incompleto |
| Varias pasadas sobre la entrada | Anotar `Sequence`/`Collection`, o `list(xs)` una vez al entrar | Un generador se agota tras una pasada |
| Limpieza dinámica de N recursos | `ExitStack` + `callback` | Orden LIFO aunque falle a mitad |

## Gotchas

- `is` solo con `None`, `True`, `False` y centinelas; con `int`, `str`, `bytes` o `float` el resultado depende del interning de CPython.
- Los argumentos se pasan por referencia al objeto: reasignar el parámetro no afecta al llamador, pero un método mutador sí.
- `__eq__` sin `__hash__` deja `__hash__ = None`. Si `a == b`, el hash debe coincidir y no cambiar mientras el objeto esté en un `dict` o `set`.
- La inmutabilidad es superficial: `frozendict({"k": [1]})` o `tuple` con una lista dentro permiten mutarla y `hash()` falla con `TypeError: unhashable type: 'list'`. Para profundidad, anida solo tipos inmutables.
- `copy.copy` comparte los hijos; `deepcopy` clona el grafo respetando ciclos pero es caro. Para cambiar un campo de un objeto inmutable, `copy.replace`.
- `memoryview` retiene el buffer: mientras viva, `.append()` o `.clear()` sobre el `bytearray` lanzan `BufferError`. Las sub-vistas (`view[a:b]`) también cuentan: libera cada una (`.release()` o `with`).
- `@contextmanager`: el `yield` va siempre dentro de `try ... finally`; sin él, la limpieza no corre cuando el cuerpo del `with` lanza.
- `__exit__` que nunca suprime: anota `-> Literal[False] | None`, no `bool | None`, para que el type checker sepa que el código tras el `with` es inalcanzable si el cuerpo siempre lanza.
- `__repr__` inequívoco para depurar, `__str__` legible, `__format__(self, spec)` para `format()`. Redacta secretos en `__repr__`.
- `copy.replace` sobre una clase propia exige que defina `__replace__`; sin él lanza `TypeError`.
- `suppress(FileNotFoundError)` en vez de `try/except: pass` al borrar temporales.
- Mover N archivos con `Path.move()` no es transaccional: cada `rename` es atómico, el conjunto no. Para atomicidad real: directorio versionado más symlink, o base de datos.
- `__del__` y el GC no garantizan momento ni orden (ni siquiera con el GC incremental de `≥3.14`): los recursos externos van en context managers.
- Un iterador devuelve `self` en `__iter__` y se agota; un iterable da uno nuevo cada vez. `if not any(xs): ...` seguido de `for x in xs` consume los elementos hasta el primero verdadero (incluido), y `for` no los ve.
- `itertools.groupby` solo agrupa adyacentes: ordena antes por la misma clave.
- `Decimal(amount)` con un `float` copia el error binario; con `str` no. `quantize` fija los decimales, no cambia la precisión del contexto.
- `datetime` naive y aware no se pueden restar ni comparar (`TypeError`); `datetime.now()` sin zona es naive y falla en cambios de horario.
- En `≥3.15`, `{**d for d in dicts}`: gana la última clave repetida.

## Checklist

Orden de revisión: dinero y fechas primero (CRITICAL), luego `finally`, `strict` y buffers.

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-MEM-01 | CRITICAL | Revisión del código de dominio | `float` para dinero, precios, tasas o saldos en vez de `Decimal` |
| CR-MEM-02 | WARNING | `uv run ruff check --select B012` | `return`, `break` o `continue` dentro de `finally` |
| CR-MEM-03 | WARNING | `uv run ruff check --select B905,B912` (`B912` cubre `map()`, con target `py314` o superior) | `zip()` o `map()` sin `strict=True` cuando las longitudes deben coincidir |
| CR-MEM-04 | WARNING | Revisión de firmas e iteradores | Función con `Iterable[T]` que recorre dos veces la entrada |
| CR-MEM-05 | WARNING | `uv run ruff check --select DTZ` | `datetime` naive (`datetime.now()` sin `UTC` o `ZoneInfo`) |
| CR-MEM-06 | WARNING | Revisión de buffers y recursos | `memoryview` sobre `bytearray` sin `with` antes de redimensionar, o apertura dinámica de recursos sin `ExitStack` |
| CR-MEM-07 | SUGGESTION | Revisión de configuración global | `dict` global mutable donde corresponde `frozendict` (`≥3.15`) o `MappingProxyType` (3.14) |

Cuando ruff ya cubre la regla en CI, revisa solo las supresiones: cada `# noqa` nombra su código y su motivo.

Un CRITICAL bloquea el merge; un WARNING exige corregir o justificar por escrito; una SUGGESTION es opcional.

## Referencias

- [references/recursos-y-copias.md](references/recursos-y-copias.md): `frozendict`, `copy.replace`, `memoryview`, `ExitStack`, `@contextmanager` y PEP 765. Ábrelo al diseñar objetos inmutables o gestionar recursos.
- [references/iteradores-numeros-fechas.md](references/iteradores-numeros-fechas.md): iteradores frente a iterables, `batched`, unpacking en comprensiones, `Decimal`, `math.integer`, `datetime`. Ábrelo al escribir pipelines o aritmética monetaria.
- [references/ejemplos.md](references/ejemplos.md): snippets verificados en 3.14/3.15 y contrastes ❌/✅. Ábrelo para copiar un patrón completo.

## Skills hermanas

Si la pregunta sale del alcance, usa la skill que corresponda:

- `python-functions-classes`: firmas, closures, decoradores, `dataclass`, descriptores.
- `python-typing`: genéricos, narrowing, `TypedDict`, tipado de `__exit__`.
- `python-errors-security`: excepciones, escritura atómica, SQLite, t-strings contra inyección.
- `python-versions`: novedades y deprecaciones de 3.14/3.15.
