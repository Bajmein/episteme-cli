# Derive, contratos de valor y conversiones

## Qué promete cada trait derivable

| Trait | Promesa | Derive razonable |
|---|---|---|
| `Debug` | Salida para programadores | Casi siempre; a mano y redactado si hay secretos |
| `Clone` / `Copy` | Duplicado explícito / implícito | `Copy` solo en tipos pequeños sin `Drop` ni recursos |
| `PartialEq` / `Eq` | Equivalencia parcial / total | `Eq` siempre que no haya `f32`/`f64` |
| `Hash` | Hash coherente con `Eq` | Junto con `Eq` |
| `PartialOrd` / `Ord` | Orden parcial / total | Lexicográfico por campos; en enums, por variantes |
| `Default` | Valor por defecto | Structs con todos los campos `Default`; enums con `#[default]` (≥1.62) |

## Contratos que el compilador no comprueba

- `a == b` implica `hash(a) == hash(b)`. Si `PartialEq` ignora un campo, `Hash` ignora el mismo. Derivar `Hash` con un `PartialEq` manual es error (`clippy::derived_hash_with_manual_eq`, `correctness`, deny por defecto).
- `Ord` manual: `partial_cmp` devuelve `Some(self.cmp(other))` (`non_canonical_partial_ord_impl`, `suspicious`); `PartialEq` coincide con `cmp == Equal`. Un `Ord` inconsistente no es UB, pero `BTreeMap`, `sort` y `BinaryHeap` dan resultados absurdos o entran en pánico.
- Claves de colección: `HashMap<K, _>` pide `Eq + Hash`; `BTreeMap<K, _>`, `Ord`. Una clave con mutabilidad interior que afecte a esos traits es un bug (`clippy::mutable_key_type`).
- `f32`/`f64` no son `Eq` ni `Ord` (NaN): `f64::total_cmp` o `ordered-float`.
- `Copy` es compromiso de API: quitarlo después rompe semver. Con `Copy`, `Clone` se deriva a la vez (`expl_impl_clone_on_copy`, `pedantic`).
- `Default` no es un constructor universal: si el valor vacío no tiene sentido (un id, una conexión), no lo implementes.
- `derive` añade `T: Trait` a cada parámetro genérico aunque el campo no lo necesite. `#[derive(Clone)] struct Shared<T>(Arc<T>)` exige `T: Clone`; con `Arc`, `PhantomData` o punteros, implementa a mano.
- `PartialEq<Otro>` compara tipos distintos (`impl PartialEq<str> for Email`); deriva solo comparaciones del mismo tipo.
- Todo tipo público es `Debug` (API Guidelines `C-DEBUG`; lint `missing_debug_implementations`, allow por defecto: actívalo en librerías). `Display` es texto para el usuario, nunca formato de serialización estable.

## Conversiones

| Trait | Cuándo | Notas |
|---|---|---|
| `From<T>` | Infalible y sin pérdida | `Into` sale gratis; implementa `From`, nunca `Into` (`from_over_into`) salvo orphan rule |
| `TryFrom<T>` | Falible | En el prelude desde 2021; `TryInto` gratis; constructor validado del newtype |
| `FromStr` | Texto externo (CLI, config, env) | Habilita `parse::<T>()`; el `Err` implementa `std::error::Error` en una librería |
| `AsRef<T>` | Argumento que solo se lee | Vista barata, no promete igualdad ni hash |
| `Borrow<T>` | Buscar en colecciones con otro tipo | Exige que `Eq`, `Ord` y `Hash` coincidan con los de `T` |
| `Display` | Texto para el usuario | Base de `ToString`; nunca implementes `ToString` (`to_string_trait_impl`) |

- Desde ≥1.100 `Infallible` es alias de `!` (`pub type Infallible = !;`): son el mismo tipo, así que no se pueden escribir `impl From<Infallible>` e `impl From<!>` a la vez (E0119).
- Orden de preferencia para `A → B`: método propio descriptivo (`to_*`, `as_*`, `into_*`) < `From` < `TryFrom` < `FromStr` si viene de texto.
- `fn new(name: impl Into<String>)` solo si la función posee el texto; si solo lee, `&str` o `impl AsRef<str>`.
- `Borrow` frente a `AsRef`: por `Borrow<str>` funciona `HashMap<String, V>::get(&str)`. Si la equivalencia no es exacta, `AsRef`; un `Borrow` incoherente hace fallar los lookups sin error.
- `Display` respeta ancho y precisión: delega en los `Display` de los campos o usa `f.pad(..)`; `write!(f, "{}", self.0)` ignora `{:>10}`.
- `Display` y `Error`: un error implementa ambos; si envuelve otro, `source()`, y su `Display` no repite el `source`.
- `FromIterator`, `Extend` e `IntoIterator` hacen que un tipo propio participe en `collect()` y `for`.
- `as` entre enteros trunca en silencio (`cast_possible_truncation`, `pedantic`): `From` si cabe siempre, `TryFrom` si no.
- Enums C-like: `Role::A as u8` va; la inversa no existe, se escribe `TryFrom<u8>` a mano.

## Structs, enums e impl

- Tres formas: con nombre, tupla (base del newtype) y unitaria (ZST: marcador de typestate o estrategia sin estado). El struct con nombre es `repr(Rust)`: el compilador reordena campos.
- Receptor más débil que sirva: `&self` antes que `&mut self` antes que `self`. También `self: Box<Self>`, `Rc<Self>`, `Pin<&mut Self>`.
- Constructores: funciones asociadas `new`, `from_*`, `with_*`; la convención de nombres es la API.
- Campo privado = invariante: todo valor existente pasó por la validación.
- `#[non_exhaustive]` (≥1.40) en structs y enums públicos que van a crecer; solo tiene efecto desde otros crates.
- `Config { verbose: true, ..Default::default() }` solo si todos los campos son visibles en ese módulo.
- Nichos: `Option<&T>`, `Option<Box<T>>` y `Option<NonZero<u64>>` miden lo que el interior. Fíjalo con `const _: () = assert!(size_of::<Option<TenantId>>() == size_of::<u64>());`. Una variante grande infla todas las instancias del enum: `Box` en ella (`large_enum_variant`, `perf`).
