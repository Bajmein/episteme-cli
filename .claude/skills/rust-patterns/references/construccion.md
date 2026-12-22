# Construcción: constructores, builder y newtype

## Constructores

- `new` para el constructor principal y obvio. Sin argumentos y sin fallo, implementa también `Default` (clippy `new_without_default`, `style`).
- Si valida: `TryFrom`/`FromStr`, y `new` solo para lo infalible. `try_new` o `new -> Result` es la alternativa.
- Varias formas de construir: constructores con nombre (`Duration::from_secs`, `Config::from_env`, `Buffer::with_capacity`). No sobrecargues con booleanos.
- `with_*` devuelve una copia modificada (`self -> Self`); `set_*` toma `&mut self`. Getters con el nombre del campo, sin `get_` (API Guidelines C-GETTER).
- `Default` derivado + `..Default::default()` cubre configuraciones con pocos opcionales; habilita `unwrap_or_default()`, `mem::take`, `Option::get_or_insert_default`.
- `#[must_use]` en constructores y métodos consumidores que devuelven el valor nuevo (clippy `must_use_candidate`, `pedantic`).
- Más de 3 o 4 parámetros opcionales: builder. Menos: struct de opciones.
- `impl Into<String>` si el constructor posee el texto; `&str` si siempre lo copia.
- `pub const fn new() -> Self` permite `static`/`const` sin `LazyLock`.

## Builder

- Consumidor (`fn name(mut self, v) -> Self`): se encadena sin préstamos, para builders de un solo uso. El más común. Anota `#[must_use]`. Si el llamador necesita reusarlo, deriva `Clone` u ofrece el estilo no consumidor.
- No consumidor (`fn name(&mut self, v) -> &mut Self`): reutilizable, más cómodo con ramas o bucles (`if tls { b.enable_tls(); }`), como `std::process::Command`; a costa de clonar o `mem::take` al materializar el producto.
- `build()` devuelve `Result<T, BuildError>` si valida o hay campos obligatorios: error de ejecución. Con typestate el error es de compilación y `build()` es infalible.
- Typestate builder: el campo obligatorio es un parámetro de tipo (`Builder<NoUrl>` sin `build()`, `Builder<HasUrl>` con él). Úsalo si el campo es parte esencial del contrato y los llamadores son muchos. Coste: más código y mensajes de error menos claros. Marcadores privados o sellados: con `pub`, añadir un estado rompe la API.

### Mano o derive

Verificado en diciembre de 2026 con `cargo info`; confirma la versión vigente y compara changelogs antes de fijar.

| Opción | Versión | Cuándo |
|---|---|---|
| A mano | - | Builder pequeño, API pública estable. No metas un derive para 3 campos |
| `bon` | 3.11.0 (MSRV 1.88) | Typestate para structs y funciones, error de compilación por campo obligatorio, `#[builder(default)]`. Opción por defecto si quieres typestate sin escribirlo |
| `typed-builder` | 0.24.0 | Typestate derivado, maduro y minimalista |
| `derive_builder` | 0.20.2 | Sin typestate (`build()` devuelve `Result`); compatibilidad con código existente |

## Newtype: parsear, no validar

Valida una vez, en la frontera, y lleva la prueba en el tipo: `Email(String)` con campo privado y `TryFrom<&str>` hace imposible un `Email` inválido; quien lo recibe no revalida.

- Newtypes por dominio: `UserId`, `OrderId`, `Email`, `NonEmptyString`, `Port`, `Percent`; ids distintos no se confunden (`charge(user: UserId, order: OrderId)`).
- Derivados mínimos: `Debug`, `Clone`, `PartialEq`, `Eq`, `Hash`; `Copy` si es pequeño. Salida con `From<Newtype> for Primitivo` y `AsRef<str>`. Nunca `From<Primitivo>` si la entrada necesita validación.
- `#[serde(try_from = "String")]` valida al deserializar: el invariante protege también la entrada externa.
- Antes de inventar uno: `NonZeroU32`, `NonZeroUsize`, `Duration`, `Ipv4Addr`, `PathBuf`, `Url` (crate `url`) ya lo son.
- Clave de `HashMap`/`HashSet`: implementa `Borrow<str>` además de `AsRef<str>` para buscar con `&str` sin construir el newtype. Solo es correcto si `Hash`/`Eq` coinciden con los de `str` (derivados sobre el `String` interior); si normalizas al construir, la búsqueda con `&str` debe normalizar igual (ver `ejemplos.md`).
- Sin `Deref<Target = String>`: expone toda la API de `String`, y con `DerefMut` permite mutar y romper el invariante.
- Sin `#[derive(Default)]` si el valor por defecto viola el invariante.
