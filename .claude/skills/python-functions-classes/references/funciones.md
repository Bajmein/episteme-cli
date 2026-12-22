# Funciones, closures, decoradores y `functools`

Detalle de las reglas de firma, closures y decoradores. Código ejecutable en [ejemplos.md](ejemplos.md).

## Firmas

- `/` (PEP 570): lo que queda a su izquierda no es contrato nominal; puedes renombrarlo sin romper a nadie y no choca con `**kwargs` (`copy.replace(obj, /, **changes)` admite un campo llamado `obj`).
- `*` (PEP 3102): umbrales, timeouts, flags y dependencias opcionales van a la derecha. Evita `connect(url, True, False)`. Ruff `FBT001`/`FBT002` lo detecta.
- Los defaults se evalúan una vez, al ejecutar el `def`, y viven en `__defaults__` y `__kwdefaults__`. Un `[]`, `{}` o `set()` se comparte entre llamadas. Valores válidos: `None`, `tuple`, `frozenset`, `frozendict()` (`≥3.15`).
- Si `None` es un valor de dominio («quitar el timeout» frente a «no tocarlo»), usa un centinela:
  - `≥3.14`: `Enum` de un solo miembro (`UNSET = _UnsetType.UNSET`); es singleton, tiene `repr` legible y `x is UNSET` estrecha el tipo.
  - `≥3.15` (PEP 661): `UNSET = sentinel("UNSET", repr="<UNSET>")`; la anotación es `int | None | sentinel`. Sobrevive a `copy` y `pickle` (`copy.copy(UNSET) is UNSET`).
- Un parámetro opcional de una API pública que cambia de nombre o de orden es un cambio de semver: por eso `/` y `*`.

## Closures

- El compilador decide en compilación si un nombre es local. Asignar (`count += 1`) sin `nonlocal` o `global` lo hace local, y leerlo antes da `UnboundLocalError`.
- Un closure no copia valores: comparte una celda. `outer.__code__.co_cellvars`, `inner.__code__.co_freevars` e `inner.__closure__[i].cell_contents` la muestran; el bytecode usa `LOAD_DEREF` y `STORE_DEREF`.
- Late binding: `[lambda x: x + step for step in range(4)]` crea cuatro funciones sobre la misma celda; todas ven el último `step`. Arreglos, por orden de preferencia:
  1. `functools.partial` (con `Placeholder` si el fijo no es el primero): objeto introspectable y serializable.
  2. Función fábrica (`def _make_adder(step): ...`): un frame y celdas nuevas por iteración.
  3. `lambda x, step=step: ...`: funciona, pero filtra un parámetro espurio a la firma pública.

## Decoradores

- Forma canónica `≥3.12`: `def deco[**P, R](func: Callable[P, R]) -> Callable[P, R]`. `Callable[..., Any]` borra el tipado de todo lo decorado.
- Un decorador que inyecta o consume el primer argumento (sesión, contexto) usa `Concatenate[Context, P]`.
- `@functools.wraps(func)` copia `__name__`, `__qualname__`, `__doc__`, `__module__`, `__type_params__` y `__annotate__`, y fija `__wrapped__`; así `inspect.signature` ve la firma original.
- Decorador con parámetros: una función exterior que devuelve el decorador (`observe(slow_ms=100)(fn)`); tipa el retorno como `Callable[[Callable[P, R]], Callable[P, R]]`.
- Decorador con estado como clase con `__slots__`:
  - `functools.update_wrapper(self, func)` por defecto falla con `AttributeError` (`__module__` es de solo lectura) cuando hay `__slots__`.
  - Declara solo los slots que copiarás (`"__name__"`, `"__wrapped__"`), pasa `assigned=("__name__",)` y `updated=()`.
  - No pongas `__module__` en `__slots__` (siempre da `ValueError`: la clase ya lo define) ni `__doc__` si la clase tiene docstring (`'__doc__' in __slots__ conflicts with class variable`).
  - Implementa `__get__` devolviendo `types.MethodType(self, instance)` o el decorador no recibe `self` en métodos.
- PEP 649 (`≥3.14`): el decorador corre al evaluar el `def`, antes de que existan las clases definidas más abajo. `func.__annotations__` o `inspect.signature(func)` con `Format.VALUE` (el defecto) lanzan `NameError` al importar. Usa `inspect.signature(func, annotation_format=Format.FORWARDREF)` o `annotationlib.get_annotations(func, format=Format.FORWARDREF)`. El resto de `annotationlib` es de `python-typing`.
- `@warnings.deprecated("mensaje", category=DeprecationWarning, stacklevel=1)` (`≥3.13`, PEP 702) avisa en runtime y marca el uso en el editor y en `ty` (`deprecated`).

## `functools`

- `Placeholder` (`≥3.14`): `partial(str.replace, _, " ", "_")` reserva huecos en cualquier posición. Un hueco sin cubrir al llamar lanza `TypeError`; no se admite como argumento nominal (`partial(f, x=_)` falla). `ty` aún infiere mal estos `partial`.
- `@lru_cache` y `@cache` exigen argumentos hashables. Sobre un método, la caché vive en la clase y guarda `self` en la clave: ninguna instancia se libera (ruff `B019`). Alternativas: `@cached_property`, o una función de módulo cacheada que reciba solo escalares.
- `@cached_property` es un descriptor sin `__set__`: escribe en `instance.__dict__`, así que no funciona con `__slots__` salvo que incluyas `"__dict__"`; `del instance.prop` limpia el valor; no usa locks, y bajo `3.14t`/`3.15t` el cálculo puede ejecutarse a la vez en varios hilos.
- `@singledispatch` y `@singledispatchmethod` despachan por el tipo del primer argumento (admiten `int | float` y ABC). Úsalos para presentación o serialización que no deba vivir en la clase de datos; la función base debe lanzar `TypeError` si el tipo no se soporta.

## Auditoría

```sh
ruff check --select B006,B008,B019,B023,FBT001,FBT002 .
```
