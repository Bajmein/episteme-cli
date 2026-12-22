---
name: rust-patterns
description: "Patrones idiomáticos de Rust: builder y typestate builder, newtype con TryFrom, guards RAII y Drop, strategy, máquinas de estados con enum, visitor, mutabilidad interior y anti-patrones (clone, Rc con RefCell, Deref). No cubre lifetimes (rust-ownership) ni typestate avanzado (rust-types)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---

# rust-patterns

Cómo construir y modelar tipos en Rust: constructores, builder, newtype, guards, strategy, estados, visitor, mutabilidad interior y qué evitar.
Rust 1.100.1, edición 2024.
Snippets compilados con `clippy -D warnings`; los de `references/` se verificaron en diciembre de 2026.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-12**: tipo con invariante (id, email, puerto) → newtype con campo privado y `TryFrom`/`FromStr`; sin `Default` derivado ni `Deref`. Motivo: «parsear, no validar», el estado inválido no se puede construir. Nunca `From<Primitivo>` si la entrada necesita validación; con `serde`, `#[serde(try_from = "String")]`.
- Recurso con limpieza → guard con `Drop`; `let _guard = ..;`, nunca `let _ = ..;` (destruye el valor al instante y no protege nada). Con `commit(self)` el guard consume su estado y en `drop` hace rollback si no se confirmó.
- Limpieza que puede fallar (flush, red) → `close(self) -> Result<..>` explícito y `Drop` como respaldo que registra o ignora. `Drop` no devuelve errores ni es `async`, y no corre con `mem::forget`, ciclos de `Rc`, `process::exit` ni `panic = "abort"`: no lo uses para garantizar seguridad.
- Rollback sin tipo propio → `std::mem::DropGuard` (≥1.100; `dismiss` lo desarma). Con MSRV menor, `scopeguard` o un tipo propio.
- Constructor sin argumentos que no falla → `pub fn new()` más `Default` (clippy `new_without_default`). Si valida, `TryFrom`/`FromStr`. Getters sin `get_`.
- Más de 3 o 4 parámetros opcionales → builder. Pocos campos con defaults razonables → `Default` + `..Default::default()`.
- Builder consumidor (`mut self -> Self`) con `#[must_use]`; `build() -> Result` si valida. Sin `bool` en firmas: enum de dos variantes o builder.
- Un `.clone()` solo para que compile → antes acorta el préstamo, `iter_mut`, `mem::take`, índices. Clona solo si hacen falta dos dueños.
- `Rc<RefCell<T>>` o `Arc<Mutex<T>>` por defecto, o grafos con enlace al padre → `&mut` hacia abajo, canales o arena + `NodeId`. Sin `Deref` para simular herencia: composición y delegación.
- Parámetros `&String`, `&Vec<T>`, `&PathBuf` → `&str`, `&[T]`, `&Path` (clippy `ptr_arg`).
- Estado que cambia en ejecución → enum con datos por variante y `fn next(self, ev) -> State`. Consume `self`; en `&mut self`, `mem::replace`; si falla tras extraer el estado, restáuralo antes del `Err`.
- Mutabilidad interior solo como detalle de implementación: `Cell` para `Copy`, `OnceCell`/`OnceLock`/`LazyLock` (≥1.70/≥1.80) para cálculo único, `RefCell` con préstamos cortos. Nunca `&RefCell<T>` ni `Rc<RefCell<T>>` en una firma pública.

## Decidir

Elige el patrón más simple que cubra el caso; sube de nivel solo si el caso lo exige.

| Situación | Patrón |
|---|---|
| ≤3 campos, defaults razonables | `Default` + `..Default::default()` |
| Construcción con validación | `TryFrom`/`new -> Result`, o builder con `build() -> Result` |
| 4+ parámetros, varios opcionales | Builder consumidor |
| Campo obligatorio crítico, muchos llamadores | Typestate builder (`bon`, `typed-builder` o a mano): error de compilación y `build()` infalible |
| Invariante de dominio (email, id, puerto) | Newtype + constructor validado |
| Recurso con limpieza obligatoria | Guard con `Drop` (+ `commit(self)`) |
| Limpieza que puede fallar | `close(self) -> Result` + `Drop` de respaldo |
| Comportamiento intercambiable, pocas variantes | `enum` + `match` |
| Una sola operación intercambiable | Closure `F: Fn` |
| Estrategias con estado o varios métodos | Trait (`Box<dyn ..>` solo si se elige en ejecución) |
| Estado según datos de entrada | Enum + `fn next(self, ev)` |
| Estado según el flujo del código | Typestate: la transición ilegal no compila |
| Operaciones sobre un enum cerrado | `match` en funciones: es el visitor |
| Recorrido reutilizable de estructura abierta | Trait `Visit` con `walk_*` |
| Árbol o grafo con enlace al padre | Arena + `NodeId` |
| Valor calculado una vez | `OnceCell`/`OnceLock`/`LazyLock` |

## Gotchas

- `let _ = guard;` destruye el guard en esa línea; con un `Mutex`, el lock no protegería nada y rustc lo rechaza (`let_underscore_lock`, lint de rustc en deny por defecto). Con `let _guard` vive hasta el final del ámbito.
- `Borrow<str>` en un newtype exige que `Hash`/`Eq` coincidan con los de `str`. Con un `Hash` manual distinto el `get("..")` falla en silencio; si normalizas al construir (minúsculas, trim), la búsqueda con `&str` debe normalizar igual.
- `RefCell`: `already borrowed` por un `borrow()` vivo en la condición de `if let`. En 2024 el temporal se suelta antes del `else`, no antes del cuerpo: cierra el ámbito antes de `borrow_mut`.
- Visitor: un `match` sobre un enum cerrado ya lo es; el trait `Visit` solo para estructuras abiertas o ajenas. Para recorrer árboles grandes, pila explícita en un `Vec`, no recursión.
- Un `drop` que entra en pánico durante un unwinding aborta el proceso.
- Orden de destrucción: campos en orden de declaración, locales en orden inverso.
- Derivar `Default` en un tipo con invariantes deja construir valores inválidos con `T::default()`.
- `mem::take` exige `Default`; sin él, `mem::replace(&mut self.state, State::Poisoned)`. Si la transición falla tras extraer el estado, la máquina queda en `Poisoned` sin que nadie lo note.
- Un builder consumidor se mueve en cada llamada: para reusarlo, deriva `Clone` u ofrece el estilo `&mut self`. Sin `#[must_use]`, «construí y descarté» pasa sin aviso.
- `impl<F: Fn(..)> Trait for F` es un blanket impl: en un trait público, otros crates no podrán implementar `Trait` para sus tipos. Seguro con tipos locales.
- Marcadores typestate `pub`: añadir un estado es un cambio incompatible; mantenlos privados o sellados.
- Un enum de estados no impide transiciones ilegales en compilación; evita el `_ =>` que las oculta (`wildcard_enum_match_arm`, `restriction`).
- Lints por defecto: `new_without_default`, `clone_on_copy`, `large_enum_variant`, `wrong_self_convention`, `let_underscore_lock`, `ptr_arg` (clippy). `redundant_clone` es `nursery`; `rc_buffer`, `rc_mutex`, `let_underscore_must_use`, `wildcard_enum_match_arm` son `restriction`.
- `Deref<Target = String>` en un newtype expone toda la API de `String`; con `DerefMut` rompe el invariante.

## Checklist

| ID | Nivel | Comando | Criterio de fallo |
|---|---|---|---|
| CR-TIP-14 | SUGGESTION | revisión | `bool` de configuración en una firma pública con dos o más parámetros; usar enum o builder. |
| CR-TIP-17 | SUGGESTION | `cargo clippy -- -W clippy::must_use_candidate` (pedantic) | Builder sin `#[must_use]` o sin validación en `build()`. |

## Referencias

- [references/construccion.md](references/construccion.md): constructores, estilos de builder, tabla de crates (`bon`, `typed-builder`, `derive_builder`) y newtype con `Borrow`/`serde`. Ábrelo al diseñar la construcción de un tipo.
- [references/comportamiento.md](references/comportamiento.md): guards y `Drop`, strategy, estados, visitor, mutabilidad interior y tabla de anti-patrones, con snippets compilados. Ábrelo al modelar comportamiento o al revisar código.
- [references/ejemplos.md](references/ejemplos.md): builder, typestate, guard con commit, newtype con `Borrow<str>`, `DropGuard` y contrastes ❌/✅. Ábrelo para copiar un patrón completo.

## Skills hermanas

- `rust-ownership`: préstamos, lifetimes, RAII, `Rc`/`Arc`, mutabilidad interior en detalle.
- `rust-traits`: structs, derive, conversiones `From`/`TryFrom`, `dyn` o genéricos.
- `rust-types`: typestate avanzado, sealed, GATs, const generics, `Send`/`Sync`.
- `rust-errors-unsafe`: `Result`, `thiserror`, panics, `unwrap` y `unsafe`.
