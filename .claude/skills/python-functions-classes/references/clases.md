# Clases, `dataclass`, descriptores y contratos

Detalle de modelado de objetos. Código ejecutable en [ejemplos.md](ejemplos.md). La frontera con Pydantic está al final; `TypedDict` y el tipado genérico son de `python-typing`.

## Qué constructo usar

- `@dataclass(slots=True, frozen=True, kw_only=True)`: por defecto para objetos de valor, eventos y DTO internos. Genera `__init__`, `__repr__`, `__eq__`, `__hash__` y `__replace__` (`≥3.13`, por eso `copy.replace(obj, campo=...)` funciona); sin `__dict__`; sin errores posicionales al evolucionar campos. Quita `frozen` solo si hay mutación real, y `slots` si necesitas `cached_property` o `weakref` sin más.
- `typing.NamedTuple`: retornos compuestos pequeños con desempaquetado (rangos, pares). No para entidades grandes.
- Clases normales: servicios, adaptadores, repositorios y agregados con dependencias e invariantes tras métodos verbales.
- Con PEP 649 (`≥3.14`) `dataclass` acepta referencias adelantadas sin comillas: `parent: WorkItem | None = None` dentro de `class WorkItem`. No hace falta `from __future__ import annotations`.

## Gotchas de `dataclass`

- Sin `kw_only=True`, una subclase con campo obligatorio tras un campo con default de la base lanza `TypeError: non-default argument ... follows default argument`.
- Con `frozen=True`, un campo derivado en `__post_init__` se asigna con `object.__setattr__(self, "campo", valor)`. Márcalo `field(init=False)`.
- Una constante de clase se anota `ClassVar[T]`. Sin anotación es constante de clase sin problema; con anotación y sin `ClassVar` pasa a ser un campo de instancia (entra en `__init__`, `fields()`, `__eq__`).
- Introspección en runtime: `get_origin(t) is ClassVar`, no `t is ClassVar` (falso para `ClassVar[int]`). Con `Format.FORWARDREF` la anotación puede llegar como `ForwardRef("ClassVar[int]")`: comprueba también `__forward_arg__`.
- `weakref.ref()` sobre una instancia con slots exige `weakref_slot=True`, o `"__weakref__"` en `__slots__`.

## `__slots__` y ciclo de vida

- `type.__call__` ejecuta `__new__(cls, ...) -> Self` (necesario al subclasificar `int`, `str`, `tuple` o `frozendict`) y luego `__init__`.
- `__slots__` sustituye `__dict__` por un arreglo de punteros (hasta ~60 % menos de memoria por instancia). Reglas:
  1. Cada subclase declara solo sus slots nuevos; si no declara `__slots__`, recupera `__dict__`.
  2. No se hereda de dos bases con slots no vacíos (`TypeError: multiple bases have instance lay-out conflict`): todo mixin lleva `__slots__ = ()`.
  3. `__weakref__` va en `__slots__` si hace falta `weakref`.

## `@property` y descriptores

- `@property` evoluciona un atributo público a calculado o validado. Debe ser rápido y sin efectos: nada de red, SQL, locks ni cómputo pesado. Eso va en un método verbal (`fetch_status()`, `load_profile()`).
- Protocolo: `__get__`, `__set__`, `__delete__`, `__set_name__(self, owner, name)`. Orden de `obj.attr` en `object.__getattribute__`:
  1. Descriptor de datos en el MRO del tipo (`__get__` más `__set__` o `__delete__`: `property`, slots, validadores). Gana siempre sobre `obj.__dict__`.
  2. `obj.__dict__`.
  3. Descriptor sin datos (funciones, `cached_property`) o atributo de clase.
  4. `type(obj).__getattr__`, solo si lo anterior falla.
- `__get__` con `instance is None` (acceso `Model.score`) devuelve `self`, nunca lanza `AttributeError`; anota los dos casos con `@overload` (`instance: None -> Self`, `instance: object -> T`). Sin eso fallan `inspect`, `help()`, `ty` y los frameworks.
- `__set_name__` recibe el nombre del atributo: úsalo para derivar el nombre de almacenamiento. Con `__slots__` en el dueño, declara también el slot con ese nombre mangled.

## MRO, mixins y composición

- C3 conserva el orden local de bases, es monótono y visita una vez cada ancestro de un diamante: `D(B, C)` con `B(A)` y `C(A)` da `D, B, C, A, object`. `super()` va al siguiente del MRO de `self`, no a la base léxica. Desde `3.14`, `super` se puede copiar y pickle.
- Mixin válido: sin estado, `__slots__ = ()`, responsabilidad única, sufijo `Mixin`, a la izquierda de la base concreta. Si intercepta `__init__`, llama a `super().__init__(*args, **kwargs)`. Declara lo que exige del huésped con un `Protocol` interno y anota `self: _HostProtocol`.
- Si el comportamiento necesita cliente HTTP, sesión, caché mutable o configuración, no es mixin: inyéctalo por composición.

## `Protocol` frente a `ABC`

| | `abc.ABC` (nominal) | `typing.Protocol` (estructural, PEP 544) |
|---|---|---|
| Relación | Herencia explícita | Ninguna: basta con firmas compatibles |
| Runtime | `TypeError` al instanciar si falta un `@abstractmethod` | Nada al instanciar; chequea `ty`. `@runtime_checkable` solo mira que existan los nombres |
| Código compartido | Sí (métodos plantilla, estado) | No; solo `...` |
| `register()` | Vale en `isinstance`; los type checkers lo ignoran | No hace falta |
| Tests y puertos | Los fakes deben heredar | Fakes sueltos, sin importar nada |

- Marca con `@typing.override` (`≥3.12`) todo método que sobrescribe: un renombrado en la base deja de pasar en silencio.
- Un `Protocol` define puertos, callbacks y contratos de mixin; un `ABC`, jerarquías cerradas de librería con implementación parcial.

## Frontera: parsear una vez (R-15)

- Pydantic v2 en la frontera con datos no confiables (HTTP, webhooks, respuestas de LLM, configuración): `ConfigDict(strict=True, extra="forbid", frozen=True)` en contratos propios; `TypeAdapter(list[T]).validate_json(raw)` valida colecciones sin envolverlas; una unión con `Field(discriminator="kind")` despacha por etiqueta; `pydantic-settings` (`BaseSettings`) carga y valida el entorno al arrancar.
- Dentro del dominio, `dataclass(frozen=True, slots=True, kw_only=True)`: ya no se revalida.
- Si la entrada es el protocolo de otro programa (un hook de agente), no uses `extra="forbid"`: ignora campos desconocidos para no romperte con versiones nuevas del protocolo (`python-cli`).
- Ejemplo ejecutable en [ejemplos-clases.md](ejemplos-clases.md).

## Auditoría

```sh
ty check --python-version 3.14 .
ruff check --select B,PLW,SIM,UP .
```
