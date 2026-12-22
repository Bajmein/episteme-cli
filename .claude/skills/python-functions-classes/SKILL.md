---
name: python-functions-classes
description: "Diseño de firmas (/, *, defaults, sentinel), closures, decoradores con ParamSpec y wraps, lru_cache, dataclass slots/frozen, descriptores, mixins y Protocol frente a ABC. Úsala al escribir o revisar esas piezas. No cubre genéricos ni narrowing (python-typing) ni patrones (python-patterns)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# python-functions-classes

Firmas, closures, decoradores y `functools`; y clases: `dataclass`, `__slots__`, descriptores, mixins y contratos con `Protocol` o `ABC`.
Línea base Python 3.14, con notas de 3.15.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-11** Parámetro opcional en una función o método: nunca un default mutable (`[]`, `{}`, `set()`); usa `None`. Si `None` es un valor válido del dominio, usa un centinela: `Enum` de un miembro en `≥3.14`, `sentinel("UNSET")` en `≥3.15`. Motivo: el default se evalúa una vez, al ejecutar el `def`, y se comparte entre llamadas.
- **R-12** Firma pública o closure en un bucle: pon `/` (PEP 570) tras lo que no es contrato nominal y `*` (PEP 3102) antes de flags, umbrales y timeouts; en un closure dentro de un bucle liga la variable con `functools.partial` o una función fábrica. Motivo: sin `/` y `*`, los nombres y el orden pasan a ser semver; los closures comparten celda, no valor (late binding).
- **R-13** Decorador u objeto de valor: el decorador lleva `@functools.wraps` y se tipa con `ParamSpec` (`def deco[**P, R](fn: Callable[P, R]) -> Callable[P, R]`); las entidades de datos usan `@dataclass(frozen=True, slots=True, kw_only=True)`. Motivo: se conservan firma, docstring y `__wrapped__`; `slots` ahorra memoria y `frozen` impide la mutación accidental. Quita `frozen` o `slots` solo si hay una razón concreta.
- **R-14** Contrato polimórfico o descriptor reutilizable: prefiere composición y `typing.Protocol` a herencia múltiple o `abc.ABC`; en un descriptor, `__get__` devuelve `self` cuando `instance is None`. Motivo: el `Protocol` no acopla fakes ni adaptadores a una jerarquía; sin `self`, `inspect`, `help()` y `ty` no pueden examinar el descriptor.
- **R-15** Carga externa (HTTP, JSON, colas, entorno): parsea, no valides repetidamente. Convierte una sola vez en la frontera a tipos con invariantes (constructor tipado o modelo Pydantic v2) y deja el dominio con `dataclass` inmutables que no vuelven a validar. En contratos propios usa `ConfigDict(strict=True, extra="forbid")`: sin coerciones silenciosas (`"123"` a `123`) ni campos desconocidos. Si la entrada es el protocolo de otro programa (p. ej. un hook), ignora lo desconocido en vez de prohibirlo (`python-cli`). Motivo: un dato malformado no debe llegar al núcleo. Un `TypedDict` sobre JSON ya construido es de `python-typing`.

Plantilla de decorador sin estado:

```python
import functools
from collections.abc import Callable


def observe[**P, R](func: Callable[P, R]) -> Callable[P, R]:
    @functools.wraps(func)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        return func(*args, **kwargs)

    return wrapper
```

Plantilla de firma con centinela (`≥3.14`):

```python
from enum import Enum, auto


class _Unset(Enum):
    UNSET = auto()


UNSET = _Unset.UNSET


def connect(url: str, /, *, retries: int = 3, timeout: float | None | _Unset = UNSET) -> None:
    if timeout is not UNSET:  # None = sin límite; UNSET = no tocar
        ...
```

## Decidir

| Situación | Usa | Motivo |
|---|---|---|
| Distinguir «omitido» de `None` | `sentinel("UNSET")` (`≥3.15`) o `Enum` de un miembro (`3.14`) | Singleton por identidad; `x is UNSET` estrecha el tipo |
| Fijar un argumento no inicial en un bucle | `partial(fn, _, fijo)` con `functools.Placeholder` (`≥3.14`) | Sin late binding; introspectable y picklable |
| Decorador sin estado (telemetría, reintentos, permisos) | `def deco[**P, R]` + `@wraps` | Tipado completo, `__wrapped__` y `__annotate__` |
| Decorador con estado (contador, circuit breaker) | Clase con `__slots__` explícitos, `update_wrapper(..., assigned=..., updated=())` y `__get__` | `update_wrapper` falla con slots; sin `__get__` pierde `self` en métodos |
| Valor derivado por instancia | `@cached_property` (necesita `__dict__`) | Se libera con la instancia |
| Caché de un cálculo de método | Función de módulo con `@lru_cache` que recibe escalares | `@lru_cache` sobre el método retiene `self` para siempre |
| Despacho por el tipo del primer argumento | `@singledispatch` o `@singledispatchmethod` | Extiende sin tocar las clases ni encadenar `isinstance` |
| Objeto de valor, evento, DTO interno | `@dataclass(slots=True, frozen=True, kw_only=True)` | Sin `__dict__`, hashable, `copy.replace()` |
| Retorno compuesto pequeño | `typing.NamedTuple` | Tupla compacta con nombres |
| Puerto de infraestructura, callback, fake de test, contrato de mixin | `typing.Protocol` | Subtipado estructural, sin herencia |
| Jerarquía cerrada con código compartido y `@override` | `abc.ABC` | `TypeError` al instanciar si falta un abstracto |
| Comportamiento transversal sin estado ni I/O | Mixin con `__slots__ = ()` y `self: _HostProtocol` | Sin conflicto de layout; el huésped se verifica |
| Comportamiento con estado, I/O o configuración | Composición con dependencia inyectada | Evita diamantes frágiles; fakes triviales |

## Gotchas

- `inspect.signature(fn)` o `fn.__annotations__` dentro de un decorador lanzan `NameError` al importar (`≥3.14`) si la anotación apunta a una clase definida más abajo: pasa `annotation_format=Format.FORWARDREF` o `annotationlib.get_annotations(fn, format=Format.FORWARDREF)`.
- `functools.update_wrapper(self, fn)` sobre una clase con `__slots__` lanza `AttributeError` (`__module__` es de solo lectura). Declara los slots a copiar (`"__name__"`, `"__wrapped__"`), pasa `assigned=("__name__",)` y `updated=()`; `__module__` en `__slots__` siempre da `ValueError`, y `__doc__` también si la clase tiene docstring.
- Un decorador de clase sin `__get__` no recibe `self` al decorar un método; con `__get__` devuelve `types.MethodType(self, instance)` (y `self` si `instance is None`).
- `@lru_cache` o `@cache` sobre un método fugan memoria (ruff `B019`). `@cached_property` no funciona con `__slots__` sin `"__dict__"` y no usa locks: en `3.14t` o `3.15t` el cálculo puede correr a la vez en varios hilos.
- `partial(f, x=Placeholder)` lanza `TypeError`: el `Placeholder` es solo posicional, y un hueco sin cubrir al llamar también. `ty` aún infiere mal el `partial` con `Placeholder`: suprime con `# ty: ignore[invalid-argument-type]` y motivo, o envuelve en una fábrica.
- Subclase de `dataclass` con campo obligatorio tras un default de la base: `TypeError`. `kw_only=True` lo evita de raíz.
- En `dataclass`, una constante anotada sin `ClassVar` (`X: int = 1`) es un campo de instancia; sin anotación es constante de clase. En introspección usa `get_origin(t) is ClassVar`, no `t is ClassVar`, y con `FORWARDREF` revisa también `ForwardRef.__forward_arg__`.
- `frozen=True` más campo derivado: asigna en `__post_init__` con `object.__setattr__(self, "campo", valor)`.
- `__slots__`: cada subclase declara los suyos o recupera `__dict__`; dos bases con slots no vacíos dan `TypeError` de layout; para `weakref`, `weakref_slot=True` o `"__weakref__"`.
- `@property` con red, SQL, locks o cómputo pesado engaña a quien lee `obj.attr`: haz un método verbal (`fetch_status()`).
- Marca con `@typing.override` (`≥3.12`) todo método que sobrescribe uno de la base o de una `ABC`.
- `ABC.register(Externo)` pasa `isinstance` pero los type checkers lo ignoran; con `Protocol` no hace falta.
- `@runtime_checkable` solo comprueba que existan los nombres, no las firmas.
- Un `Protocol` con estado o código compartido ya no es un contrato: usa `ABC` o composición.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-FUN-01 | CRITICAL | `uv run ruff check --select B006,B008` | Hay un default mutable (`[]`, `{}`) en una firma |
| CR-FUN-02 | WARNING | `uv run ruff check --select B023` | Un closure en un bucle captura la variable de iteración por late binding |
| CR-FUN-03 | WARNING | Revisión de decoradores | Un decorador no usa `@functools.wraps` o reduce la firma a `(*args: Any, **kwargs: Any) -> Any` pudiendo usar `ParamSpec` |
| CR-FUN-04 | SUGGESTION | Revisión de APIs públicas | Una función pública con 3 o más parámetros booleanos o posicionales ambiguos sin `/` ni `*` |
| CR-FUN-05 | WARNING | Revisión de clases y descriptores | El `__get__` de un descriptor falla con `instance is None` (debe devolver `self`), o se usa `None` de centinela cuando `None` es un valor válido |
| CR-TIP-06 | SUGGESTION | Revisión de modelos | Un `@dataclass` de dominio sin `frozen=True, slots=True` que no necesita mutar, o una `abc.ABC` donde bastaba un `Protocol` |

Un CRITICAL bloquea el merge; un WARNING pide corregir o justificar por escrito; un SUGGESTION es opcional. Una supresión (`# noqa: CODE`, `# ty: ignore[regla]`) nombra la regla y su motivo.

## Referencias

- [references/funciones.md](references/funciones.md): ábrelo para el detalle de firmas, celdas de closure, decoradores (incluido el de clase con slots), PEP 649, `functools` y la comprobación con ruff.
- [references/clases.md](references/clases.md): ábrelo para `dataclass` y sus errores, `__slots__`, el orden de búsqueda de atributos, descriptores, MRO, mixins y la tabla `Protocol` frente a `ABC`.
- [references/ejemplos.md](references/ejemplos.md): ábrelo cuando necesites código de funciones que ya se ejecutó (3.15.0) y los contrastes ❌/✅ (centinelas, late binding, decoradores, caché).
- [references/ejemplos-clases.md](references/ejemplos-clases.md): ábrelo cuando necesites el equivalente para descriptores, `dataclass`, `Protocol`, `ABC` y mixins.

## Skills hermanas

- `python-typing`: genéricos, narrowing, `TypedDict`, `annotationlib` y `ty`.
- `python-patterns`: patrones idiomáticos y cuándo no usarlos.
- `python-data-model`: objetos, copias, recursos, iteradores y `Decimal`.
- `python-architecture`: puertos `Protocol` e hexagonal, layout e imports.
