---
name: rust-traits
description: "Diseño de structs, enums y traits en Rust: derive, From/TryFrom/FromStr/AsRef/Borrow, Display, Ord y Hash a mano, orphan rule, blanket impls, dyn frente a genéricos, sealed y extension traits. No cubre lifetimes, GATs, builders ni errores: ver rust-ownership, rust-types, rust-patterns, rust-errors-unsafe."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---

# rust-traits

Modelado con structs, enums y traits: derive y contratos de valor, conversiones, coherencia de impls y elección entre `dyn`, genéricos y enum.
Edición 2024, Rust ≥1.85; lo que exige más versión lleva su marca `≥1.NN`.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

Cada regla: disparador, acción, motivo.

- **R-10. Conversión entre enteros** (`x as u8`): usa `From` si cabe siempre y `TryFrom` si puede fallar.
  Motivo: `as` trunca en silencio (`cast_possible_truncation`, `pedantic`).
- **R-11. Conversión entre tipos propios**:
  implementa `From`, `TryFrom` o `FromStr`; nunca `Into` ni `ToString` a mano.
  Motivo: `Into` y `to_string` salen gratis de `From` y `Display` (`clippy::from_over_into`, `to_string_trait_impl`, ambos `style`). Excepción de `Into`: orphan rule, raro.
- **R-13. `Ord`, `PartialOrd`, `Eq` o `Hash` a mano**:
  `partial_cmp` es `Some(self.cmp(other))`; `Eq`, `Hash` y `Ord` ignoran exactamente los mismos campos; `a == b` implica `hash(a) == hash(b)`.
  Motivo: `HashMap`, `BTreeMap`, `sort` y `BinaryHeap` fallan en silencio (`non_canonical_partial_ord_impl`, `suspicious`; `derived_hash_with_manual_eq`, `correctness`).
- **R-14. Trait usado como `dyn`**:
  pon `where Self: Sized` a los métodos genéricos, `async` o `-> impl Trait`, y `+ Send + Sync` al objeto que cruza hilos.
  Motivo: sin esa cota el trait deja de ser dyn compatible y `Box<dyn Trait>` no es `Send`. Si el trait es público, añade `fn _assert(_: &dyn Trait) {}`.

## Decidir

Elige antes de escribir el tipo o el trait:

| Necesidad | Elección |
|---|---|
| Un tipo concreto conocido, ruta caliente | Genérico `T: Trait` o `impl Trait` |
| Conjunto abierto (plugins) | `Box<dyn Trait + Send + Sync>` |
| Conjunto cerrado de variantes | `enum` y `match` |
| `dyn` y genéricos en la misma API | Función genérica fina que delega en una interna con `&dyn` |
| Conversión infalible / falible / desde texto | `From` / `TryFrom` / `FromStr` |
| Argumento que solo se lee | `impl AsRef<str>` o `impl AsRef<Path>` |
| Argumento que se posee | `impl Into<String>` o `String` |
| Buscar en `HashMap<String, V>` con `&str` | `Borrow<str>` coherente con `Eq` y `Hash` |
| Añadir métodos a un tipo ajeno | Extension trait `*Ext` sobre `str` o `[T]` |
| Trait ajeno para tipo ajeno | Newtype local o trait local |
| Trait público que podrá crecer | Sealed trait |
| Compartir comportamiento | Trait con método por defecto o composición; nunca `Deref` |
| Genérico sobre `Arc<T>` o `PhantomData<T>` | `Clone` manual sin `T: Clone` |
| Enum con una variante grande y rara | `Box` en esa variante |
| Valor vacío sin sentido (id, conexión) | Sin `Default`: `new` o builder |

## Gotchas

Lo que un modelo competente suele fallar:

- Añadir un método genérico, que devuelva o reciba `Self` como tipo, con genéricos de tipo, `async fn` o `-> impl Trait` a un trait público sin `where Self: Sized` rompe el uso como `dyn` sin aviso en el crate.
- `Box<dyn Trait>` es `'static` y no es `Send` por defecto: `Box<dyn Trait + Send + 'a>` si presta o cruza hilos. `Send` y `Sync` no se heredan del trait.
- `derive` añade `T: Trait` a cada parámetro genérico: `#[derive(Clone)] struct Shared<T>(Arc<T>)` exige `T: Clone` sin necesitarlo.
- `derive(Hash)` con `PartialEq` manual: la clave recién insertada puede no encontrarse. El compilador no lo ve; clippy sí, y el lint es deny.
- `Borrow` incoherente con `Eq`/`Hash` rompe los lookups sin error; si la equivalencia no es exacta, `AsRef`.
- `derive(Default)` en tipos con invariantes crea valores que `new` nunca permitiría (id 0, cadena vacía).
- `Deref<Target = Base>` como herencia filtra la API interna y no satisface `T: Base`; solo para punteros y vistas.
- `write!(f, "{}", self.0)` en `Display` ignora `{:>10}`; `f.pad(..)` lo respeta.
- Un blanket impl nuevo en un trait público, o quitar `Copy` o `#[non_exhaustive]`, es cambio incompatible de semver.
- Upcasting `dyn Sub` a `dyn Super` es estable desde ≥1.86; antes, un `as_super` por subtrait. La especialización es [nightly].
- `to_string()` sobre `&&str` o `String` en un bucle caliente asigna cada vez: `write!` a un buffer reutilizado.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-TIP-01 | CRITICAL | `cargo clippy -- -D clippy::derived_hash_with_manual_eq -D clippy::non_canonical_partial_ord_impl` | `Hash`, `Ord` o `Eq` manuales incoherentes: el orden ignora un campo que la igualdad usa, o `PartialOrd` no delega en `Ord` |
| CR-TIP-02 | CRITICAL | `cargo clippy -- -D clippy::mutable_key_type` | Clave de `HashMap` o `BTreeMap` con mutabilidad interior que afecta a `Eq`, `Hash` u `Ord` |
| CR-TIP-05 | WARNING | `cargo clippy -- -D clippy::from_over_into -D clippy::to_string_trait_impl` | `impl Into` o `impl ToString` escritos a mano |
| CR-TIP-06 | WARNING | revisión | `Deref` o `DerefMut` simulando herencia en un tipo que no es puntero inteligente ni vista |
| CR-TIP-07 | WARNING | `cargo clippy -- -D clippy::new_without_default`; revisión | `pub fn new() -> Self` sin `Default` (lo detecta clippy); `Default` derivado en un tipo con invariantes (solo revisión) |
| CR-TIP-10 | WARNING | `cargo semver-checks` (herramienta externa: `cargo install cargo-semver-checks`); revisión | Blanket impl nuevo en un trait público; falta `#[non_exhaustive]` en enums o structs públicos que crecerán |
| CR-TIP-12 | WARNING | `cargo clippy -- -D clippy::cast_possible_truncation` | `as` entre enteros con posible truncamiento |
| CR-TIP-16 | SUGGESTION | revisión | `Box<dyn Trait>` con un conjunto cerrado de variantes: usa `enum` y `match` |
| CR-TIP-18 | SUGGESTION | revisión | `Display` que ignora el formateador (`write!` en vez de `f.pad`) |
| CR-TIP-19 | CRITICAL | revisión; `cargo test` con un `HashMap` de prueba | `impl Borrow<T>` cuyos `Eq`, `Ord` o `Hash` difieren de los del propietario; usa `AsRef<T>` si no hay equivalencia exacta |
| CR-TIP-20 | WARNING | `cargo clippy -- -W missing-debug-implementations`, o `[lints.rust] missing_debug_implementations = "warn"` | Tipo público sin `Debug`; si guarda secretos, `Debug` redactado a mano |
| CR-TIP-21 | WARNING | revisión | `#[derive(Clone)]` sobre un tipo genérico con `Arc<T>` o `PhantomData<T>` que impone `T: Clone` innecesario |

## Referencias

- [references/derive-conversiones.md](references/derive-conversiones.md): contratos de cada derive, tabla de conversiones, `Borrow` frente a `AsRef`, nichos, `non_exhaustive`. Ábrelo al derivar o implementar conversiones.
- [references/dyn-coherencia.md](references/dyn-coherencia.md): reglas de dyn compatibility, `Send`, upcasting, orphan rule, blanket impls, sealed y extension traits. Ábrelo al diseñar un trait o un `dyn`.
- [references/ejemplos.md](references/ejemplos.md): snippets compilados (newtype validado, `Eq`/`Hash`/`Borrow`, `Clone` sin bound, `dyn` con `where Self: Sized`) y contrastes ❌/✅. Ábrelo para copiar un patrón.

## Skills hermanas

- `rust-ownership`: préstamos, lifetimes, `Rc`/`Arc`, mutabilidad interior.
- `rust-types`: GATs, const generics, `impl Trait`, varianza, `Send`/`Sync`, typestate.
- `rust-patterns`: builder, newtype, guards, anti-patrones.
- `rust-errors-unsafe`: `Result`, `thiserror`, panics, `unsafe`.
