---
name: python-typing
description: "Tipado estático moderno en Python 3.14/3.15: genéricos PEP 695, TypeIs, assert_never, TypedDict cerrado, NewType, annotationlib, supresiones y ty en CI. Úsala al anotar, narrowing, Any u object, type ignore. No cubre Protocol vs ABC, ParamSpec ni decoradores tipados (python-functions-classes), ni migración de versión (python-versions)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# python-typing

Tipado estático moderno (PEP 695/696/705/728/742/747/649), introspección de anotaciones con `annotationlib` y verificación con `ty`.
No cubre cuándo elegir `Protocol` o ABC ni el diseño de clases; tampoco `requires-python` ni deprecaciones.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

Invariantes: el tipado no cuesta nada en runtime; `object` + narrowing en lugar de `Any`; la varianza depende de si una posición produce o consume valores (parámetros de solo lectura: `Sequence`, `Mapping`, `Iterable`).

- **R-16** Anotar genéricos, alias o contenedores en código nuevo → sintaxis PEP 695 (`class C[T]:`, `def f[T](...)`, `type A = ...`, defaults PEP 696 `class Box[T = object]`), uniones `X | Y` y protocolos de `collections.abc`. No `typing.List`/`Dict`/`Optional` ni `TypeVar` clásico. Motivo: varianza inferida y sin colisiones de `TypeVar`. `≥3.12` (defaults `≥3.13`).
- **R-17** Tipar un valor de forma desconocida → `object` y estrechar con `isinstance()` o `TypeIs`, nunca `Any` por defecto. Al validar `int`, descartar `bool` (`isinstance(x, int) and not isinstance(x, bool)`). Motivo: `Any` apaga el análisis aguas abajo y `bool` es subclase de `int`. `TypeIs` `≥3.13`.
- **R-18** Modelar uniones cerradas, IDs o dicts tipados → cerrar cada `match` sobre unión, `Literal` o `Enum` con `case _ as unreachable: assert_never(unreachable)`; `NewType` para IDs que comparten primitivo; `ReadOnly` (PEP 705, `≥3.13`) y `closed=True`/`extra_items=` (PEP 728, `≥3.15`; `≥3.14` con `typing_extensions>=4.16.0`) en `TypedDict`. Motivo: una variante olvidada o un ID cruzado se vuelve error estático.
- **R-19** Inspeccionar anotaciones en runtime → `annotationlib.get_annotations(obj, format=...)` con `Format.VALUE`, `FORWARDREF` o `STRING`. Nunca leer `obj.__annotations__` a mano ni hacer `eval()` de strings. Motivo: las anotaciones son perezosas desde PEP 649/749 y `eval` es inseguro. `≥3.14`.
- **R-20** Verificar o suprimir → `uv run ty check` en CI sobre cada versión soportada (`--python-version 3.14`, `3.15`). Suprimir solo con `# ty: ignore[codigo-regla]  # motivo`; nunca `# ty: ignore` ni `# type: ignore` desnudos. Un solo verificador principal; cambiarlo (ver «Decidir») solo con razón.

## Decidir

| Situación | Usa | Por qué |
|---|---|---|
| Estrechar `A \| B` en un helper | `-> TypeIs[A]` (`≥3.13`) | Estrecha `if` y `else`; `TypeGuard` no toca el `else` |
| `TypeGuard` | solo si el predicado no es bicondicional o `T` no es subtipo de la entrada | `TypeIs` exige `True` si y solo si pertenece a `T` |
| IDs o unidades con el mismo primitivo | `NewType("UserId", int)` | Coste cero y argumentos cruzados detectados |
| Contrato JSON sin claves extra ni mutación | `TypedDict` con `closed=True` + `ReadOnly[...]` | Cierra el subtipado y permite covarianza |
| Claves dinámicas de un solo tipo | `TypedDict(..., extra_items=T)` | Tipa `.values()` e `.items()` |
| Recibir `int \| str` o `Annotated[...]` como argumento | `TypeForm[T]` (`≥3.15`; `≥3.14` con `typing_extensions>=4.16.0`) | `type[T]` solo acepta clases |
| Parámetro de solo lectura | `Sequence`, `Mapping`, `Iterable` | `list`/`dict` son invariantes y rechazan `list[int]` donde pides `list[int \| float]` |
| Función que lee cualquier `TypedDict` | `Mapping[str, object]` | Un `TypedDict` no es asignable a `dict[str, object]` |
| Atributo de `Protocol` solo de lectura | `@property` (`ReadOnly[...]` es solo para campos de `TypedDict`: `ty` da `invalid-type-form`) | Un atributo mutable es invariante |
| Anotaciones en runtime, tipos ya cargados | `Format.VALUE` | Lanza `NameError` si falta algo |
| Decoradores, metaclases, dataclass, Pydantic al definir clases | `Format.FORWARDREF` | Devuelve `ForwardRef` en vez de fallar |
| Docs o serialización de esquemas | `Format.STRING` | No evalúa nada |
| Proteger una API de subclases o métodos huérfanos | `@final`, `@override` (PEP 698), `Final` | El verificador detecta la herencia o el override roto |
| Factoría o API fluida que devuelve la propia clase | `-> Self` (PEP 673) | Sigue correcto en subclases |
| Metadatos para Pydantic o validadores | `Annotated[T, meta]` | El verificador ve `T`; el runtime ve `meta` |
| Repo legado grande sin tipado | `ty check --update-baseline` (preview) y cero errores nuevos | Congela la deuda; no mezcla verificadores sin regla |
| Plugin de mypy imprescindible o contrato externo | `mypy`/`basedpyright` principal, o `ty` + `mypy` en transición | Única razón para no usar `ty` |

## Gotchas

- Con PEP 695 la varianza se infiere solo si `T` aparece en posición de salida (retorno o `@property`). Hoy `ty` no infiere covariante un `@dataclass(frozen=True)` con campo `value: T` (comprobado en diciembre de 2026): expón `T` con una `@property` de solo lectura.
- `type X = ...` es un `TypeAliasType` perezoso: admite recursión sin comillas, pero no es una clase (`isinstance(x, X)` falla; usa los miembros de la unión).
- `@runtime_checkable` solo comprueba que existan los nombres, no firmas ni tipos, y cuesta O(miembros) por llamada: no en bucles calientes. Para exigir varios protocolos, crea `class Host(A, B, Protocol): pass`.
- `int | str` es `types.UnionType`, no un `type`: `isinstance(int | str, type)` es `False`. Un validador de `TypeForm` descompone con `get_origin()`/`get_args()` (`Annotated`, `Union`, `UnionType`).
- Narrowing de atributos mutables: tras `if self.conn is not None:` y una llamada a otro método, `self.conn` puede ser `None` en runtime aunque `ty` y pyright no avisan (no invalidan por llamadas). Guarda en una local: `conn = self.conn`.
- Los imports bajo `TYPE_CHECKING` no existen en runtime: `get_annotations(..., format=Format.VALUE)` lanza `NameError`. Los consumidores en runtime usan `FORWARDREF` (o `model_rebuild` en Pydantic). `TYPE_CHECKING` y `lazy import` siguen haciendo falta para ciclos entre módulos.
- Para resolver una `ForwardRef` después, usa `typing.evaluate_forward_ref(ref, globals=...)`; `_evaluate()` está deprecado. No pases `VALUE_WITH_FAKE_GLOBALS` (uso interno).
- El `# type: ignore` desnudo lo detecta la regex del checklist, pero un `# ty: ignore[regla]` con regla renombrada solo emite el aviso `renamed-rule-in-ignore-comment`: léelo. `ty` avisa de supresiones sin efecto (`unused-ignore-comment`); bórralas.
- Anti-patrón: `def avg(xs: list[int | float])` rechaza `list[int]`. Acepta `Sequence[int | float]` y devuelve tipos concretos.
- `@disjoint_base` (PEP 800, `≥3.15`; `≥3.14` con `typing_extensions>=4.16.0`) marca clases con layout C incompatible para que el verificador rechace herencias múltiples imposibles antes del `TypeError` de runtime.
- `NewType` es identidad en runtime: no valida nada ni sirve para `isinstance`.

## Checklist

- **CR-TIP-01** CRITICAL: `uv run ty check` (y `--python-version` de cada versión soportada). Falla con cualquier error de tipo.
- **CR-TIP-02** CRITICAL: `rg -P '#\s*(ty|type):\s*ignore(?!\[)' src/`. Falla con cualquier coincidencia: supresión sin código de regla.
- **CR-TIP-03** WARNING: revisión de firmas. Falla con `Any` injustificado donde cabe `object` + narrowing o un genérico PEP 695.
- **CR-TIP-04** WARNING: revisión de narrowing. Falla con `isinstance(x, int)` sin descartar `bool` en un validador estricto.
- **CR-TIP-05** WARNING: revisión de `match` y anotaciones. Falla con un `match` sobre unión o `Enum` cerrado sin `assert_never()`, o con lectura directa de `.__annotations__` en lugar de `annotationlib.get_annotations()`.
- **CR-VER-06** WARNING: `uv run ruff check --select UP006,UP007,UP035,UP040,UP043,UP045,UP046,UP047`. Falla con `typing.List`, `Optional`, `TypeVar` o `TypeAlias` clásicos en proyectos `≥3.14`.

## Referencias

- [references/ejemplos.md](references/ejemplos.md): snippets ejecutados y contrastes ❌/✅ (genéricos, `TypeIs`, `assert_never`, `TypedDict`, `TypeForm`, `annotationlib`). Ábrelo antes de escribir código con estas construcciones.
- [references/verificadores.md](references/verificadores.md): `ty` (configuración, baseline, reglas), comparativa con Pyrefly, basedpyright, Pyright y mypy, y comandos de auditoría. Ábrelo al elegir o configurar el verificador.

## Skills hermanas

- `python-functions-classes`: `Protocol` o ABC, dataclass, decoradores con `ParamSpec`.
- `python-versions`: `requires-python`, novedades 3.14/3.15 y migración PEP 649.
- `python-testing`: CI, pytest y puertas de calidad.
- `python-architecture`: `pyproject.toml`, uv y `[tool.ty]` en el proyecto.
