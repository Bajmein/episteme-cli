# Recursos, copias e inmutabilidad

## Modelo de objetos

Todo valor es un objeto en el heap; las variables son nombres ligados a referencias. En builds free-threaded (`3.14t`/`3.15t`) el conteo de referencias es sesgado: el hilo propietario cuenta sin atómicas y los singletons (`None`, `True`, `False`), los enteros pequeños y los tipos estáticos son inmortales. Desde `≥3.14` el recolector de ciclos es incremental (pausas mucho menores en heaps grandes), pero `__del__` sigue sin garantía de momento ni de orden.

## Copias

- `copy.copy(obj)`: contenedor nuevo, mismos hijos.
- `copy.deepcopy(obj, memo)`: grafo completo respetando ciclos por `memo`; caro en CPU y memoria.
- `copy.replace(obj, /, **changes)` (`≥3.13`) y `__replace__()`: mismo tipo, cambia solo los campos indicados. Nativo en `dataclass`, `namedtuple`, `NamedTuple` y los tipos de `datetime`. Para una clase propia, implementa `__replace__`.

## frozendict (`≥3.15`, PEP 814)

- Built-in inmutable con tabla hash propia: orden de inserción, lectura O(1), hash cacheado. Hereda de `object`, no de `dict`: `isinstance(fd, dict)` es `False` y `dict.__setitem__(fd, k, v)` lanza `TypeError`.
- `fd | otro` devuelve un `frozendict` nuevo; `fd.copy() is fd`; `json.dumps(fd)` funciona.
- Hashable si claves y valores lo son: sirve de clave de `dict`/`set`, de argumento de `@lru_cache` y de default seguro en una firma.
- Frente a `MappingProxyType`: este es una vista dinámica no hashable sobre un `dict` que sigue siendo mutable para quien conserve la referencia.
- En 3.14 no hay equivalente C: `MappingProxyType(dict(data))` para solo lectura, `tuple(sorted(data.items()))` para hashable.
- Superficial: con un valor mutable dentro, `hash()` lanza `TypeError`.

## Context managers y recursos

- Todo recurso externo (archivos, sockets, locks, transacciones, buffers) va con `with`.
- `@contextmanager`: `yield` dentro de `try ... finally`; el `with` inyecta la excepción en el `yield` con `gen.throw()`.
- `ExitStack`: número dinámico de recursos, LIFO. `stack.callback(fn, arg)` registra la limpieza sin capturar la variable del bucle (con `lambda` se captura tarde).
- `suppress(*excs)` expresa el descarte intencional de una excepción concreta.
- Si `__exit__` nunca suprime, anótalo `-> Literal[False] | None`.
- PEP 765 (`≥3.14`): `return`, `break` o `continue` que abandonan un `finally` emiten `SyntaxWarning` (con `-W error`, el `compile` falla con `SyntaxError`). Mueve el flujo fuera del `finally`.

## memoryview y buffer protocol

- Rebanar `bytes`/`bytearray` copia; `memoryview(buf)[a:b]` no. `.cast("I")` reinterpreta tipos C; `struct.unpack_from(fmt, view, off)` lee sin copiar.
- Mientras exista cualquier vista (también las sub-vistas) sobre un `bytearray`, redimensionarlo lanza `BufferError`.
- `with memoryview(buf) as v:` libera al salir; una vista devuelta a quien llama es responsabilidad de quien la recibe (`.release()`).
- El mismo protocolo da interoperabilidad zero-copy con NumPy, Arrow y Polars.
- Un `Path.move()` por archivo es atómico en el mismo filesystem; mover varios no lo es (ver Gotchas de `SKILL.md`).
