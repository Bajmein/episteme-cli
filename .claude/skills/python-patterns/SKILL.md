---
name: python-patterns
description: "Patrones idiomáticos en Python ≥3.14: factories, registry, builder, adapter, strategy, command bus, hooks y máquinas de estado, y cuándo NO usar el patrón GoF. Úsala al diseñar o revisar clases y abstracciones. No cubre layout ni imports (python-architecture) ni Protocol/dataclass (python-functions-classes)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# python-patterns

Patrones de diseño en su forma idiomática de Python (≥3.14) y el criterio para no importar la jerarquía clásica.
Cubre creacionales, estructurales y de comportamiento.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

Clases, funciones y módulos ya son objetos de primera clase y el polimorfismo es estructural (`Protocol`). Antes de añadir una jerarquía, aplica dos filtros: (1) una abstracción de un solo método y sin estado es una función o `Callable`, no una clase; (2) las invariantes se validan una vez, al construir el tipo.

- Abstracción de un solo método y sin estado → función o `type X = Callable[...]`, no clase. La propia clase es ya una factoría: pásala como `Callable[[], Port]`, sin `Creator` ni herencia.
- Un valor de dominio entra por un constructor que valida una sola vez en la frontera («parsear, no validar») y devuelve un objeto inmutable (`@dataclass(frozen=True, slots=True)`). Valida en `__post_init__` o en `parse()`/`from_raw()`; el núcleo no vuelve a validar.
- Objeto con varias fuentes (dict, JSON, entorno, CLI) → un `@classmethod` por fuente que devuelve `Self` (`from_dict`, `from_environment`); nunca un `__init__` con banderas. Anotar `-> BaseConfig` en vez de `Self` rompe las subclases.
- Al deserializar `dict[str, object]`, haz narrowing con helpers y descarta `bool` antes de `int` (`isinstance(True, int)` es `True`). Nada de `cast` ni `# ty: ignore` para callar al checker.
- Familia abierta (formatos, codecs, plugins, subcomandos) → registry `dict[str, Callable[[], T]]` poblado con decorador o `__init_subclass__`. Guarda factorías o clases, nunca instancias, y falla si la clave ya existe. Con arranque sensible, difiere el import (`importlib.import_module`; `lazy import` ≥3.15).
- Builder fluido (`-> Self`, `build()` que devuelve el dataclass frozen) solo con más de 4 opciones o invariantes cruzadas entre campos. Con menos, argumentos por keyword con valores por defecto.
- Servicio externo (SDK, cliente HTTP, binario como `git`) → Adapter que implementa un `Protocol` estrecho definido por el consumidor. Traduce argumentos, captura errores de bajo nivel (`CalledProcessError`, `TimeoutExpired`) y se sustituye en tests por un fake, sin `mock.patch`.
- Auditoría, métricas, caché o reintentos sobre un puerto → decorador de instancia que cumple el mismo `Protocol`. Emite a un `logging.Logger` o a un sink inyectado, nunca a `_ = f"..."`.
- Facade: un método por caso de uso cohesivo, con precondiciones explícitas. Si acumula operaciones sin relación, es un God Object.
- Strategy: `Callable` si no hay estado; `Protocol` solo con varios métodos coordinados o estado propio (p. ej. rate limiter con ventana).
- Command: dataclass frozen con tipos exactos. En el bus, `register[C]` envuelve el handler en un adaptador que hace `isinstance(command, command_type)` antes de `handle`, para seguridad estática y en runtime sin supresiones.
- Extensión de un flujo → hooks opcionales (`Callable[[T], None] | None`) en un dataclass, en vez de Template Method con métodos abstractos (acopla al ciclo del padre y al MRO).
- Estados finitos → una sola función con `match` sobre el estado actual (o `(estado, evento)`), el evento comprobado en cada rama, y `assert_never` en el `case _`. Si cada estado lleva datos propios, unión cerrada `type S = Draft | Published` de dataclasses frozen en lugar de `Enum`.
- Importes y tasas: `Decimal` con `quantize()` explícito, o enteros en unidades mínimas. Nunca `float`.
- XML o texto estructurado: `ElementTree` (que escapa) con nombres de etiqueta validados; nunca f-strings.

## Decidir

| Situación | Usa | Por qué |
|---|---|---|
| Construir desde JSON, dict, entorno o archivo | `@classmethod` + `Self` + helpers de narrowing | preserva el subtipo, sin `__init__` sobrecargado |
| Extender formatos o plugins sin tocar el despachador | Registry de factorías | abierto/cerrado sin `if`/`elif` crecientes |
| Inyectar una dependencia bajo demanda | `Callable[[], Port]` + `Protocol` | acepta clases, closures y `functools.partial` |
| Familia coherente de infraestructura (SQL + transacciones) | Abstract Factory como `Protocol` | acopla solo a contratos |
| Objeto inmutable con más de 4 opciones o invariantes cruzadas | Builder fluido | sin estados parciales |
| Aislar un SDK o CLI externo | Adapter sobre `Protocol` | fakes sin monkey-patching |
| Añadir telemetría o reintentos en runtime | Decorador de instancia | sin explosión de subclases |
| Algoritmo intercambiable de un método | `Callable` | evita clases de un método |
| Árbol de nodos con operaciones que crecen más que los tipos | Funciones con `match` sobre unión cerrada | el `Protocol` no se llena de métodos |
| Flujo con estados y transiciones reguladas | `Enum` o unión + `match` + `assert_never` | transiciones en un solo lugar, exhaustividad estática |

Cuándo no usarlos: no hay patrón si una función basta; Builder con pocas opciones, Abstract Factory con una sola familia y Registry con dos casos fijos son indirección sin beneficio.

## Forma mínima

Constructor por fuente que parsea una vez y devuelve un objeto inmutable:

```python
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self


def parse_int(raw: object, name: str) -> int:
    if isinstance(raw, bool):  # bool es subclase de int
        raise TypeError(f"{name} no acepta booleanos")
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str):
        return int(raw.strip())
    raise TypeError(f"{name}: tipo no soportado {type(raw).__name__}")


@dataclass(frozen=True, slots=True)
class Port:
    value: int

    def __post_init__(self) -> None:
        if not 1 <= self.value <= 65535:
            raise ValueError(f"puerto fuera de rango: {self.value}")

    @classmethod
    def from_mapping(cls, data: Mapping[str, object]) -> Self:
        return cls(parse_int(data.get("port", 5432), "port"))
```

## Gotchas

- Un registry con atributo de clase mutable (`_registry: dict[str, Serializer] = {}`) con instancias comparte estado entre tests e hilos: guarda factorías o crea el registro en la raíz de composición.
- `def f(x=make_x())` ejecuta la llamada una vez al importar y deja un singleton mutable (`B008`). Usa `None` en la firma e instancia dentro.
- `{"port": true}` en JSON pasa como entero si solo compruebas `isinstance(raw, int)`.
- Un decorador de auditoría que formatea y descarta el texto parece observabilidad y no emite nada; el test debe verificar el sink.
- `ruff --select S` marca `S603`/`S607` en el adaptador de `git` y `S314` al parsear XML: comprueba que el origen es fijo o propio antes de suprimir, con una línea de motivo.

## Checklist

| ID | Nivel | Comando | Criterio de fallo |
|---|---|---|---|
| CR-PAT-01 | WARNING | revisión de la frontera de dominio | Se valida lo mismo en varios puntos del dominio en vez de parsear una vez en la frontera hacia tipos con invariantes. |
| CR-PAT-02 | SUGGESTION | revisión manual: busca clases con un único método público y sin atributos (ruff no tiene regla para esto) | Clase de un solo método sin estado que envuelve lógica trivial donde bastaba una función o `Callable`. |

## Referencias

- [references/creacionales.md](references/creacionales.md): código completo y verificado de classmethod/`Self`, registry con XML seguro, factoría inyectable y builder. Ábrelo al implementar uno.
- [references/comportamiento.md](references/comportamiento.md): código completo de adapter, facade, decorador de instancia, composite, strategy, command bus tipado, hooks y máquina de estados.
- [references/ejemplos.md](references/ejemplos.md): contrastes ❌/✅ (jerarquía GoF, XML con f-strings y `float`, factoría en el default) y comandos de verificación.

## Skills hermanas

- `python-functions-classes`: firmas, closures, decoradores, dataclass, descriptores, Protocol o ABC.
- `python-typing`: genéricos, narrowing, TypedDict, `ty`.
- `python-architecture`: layout, imports, hexagonal, raíz de composición.
- `python-data-model`: Decimal, copias, recursos e iteradores.
