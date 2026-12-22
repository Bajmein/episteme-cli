---
name: rust-types
description: "Tipos avanzados en Rust: GATs, const generics, impl Trait y use(..) en edición 2024, RPITIT, async fn en traits, varianza, PhantomData, Send/Sync, never type y typestate. Úsala al escribir o revisar genéricos y bounds. No cubre traits ni dyn (rust-traits) ni newtype o builder (rust-patterns)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---
# rust-types

Genéricos y bounds, tipos asociados y GATs, const generics, `impl Trait` (captura, RPITIT, `async fn` en traits), varianza y `PhantomData`, auto traits (`Send`, `Sync`, `Unpin`), `!` y typestate.
Baseline: Rust 1.100.1, edición 2024.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-15** `-> impl Trait` en edición 2024 o migrado a ella → revisa los lifetimes capturados y exclúyelos con `use<..>` (`+ use<'a>`, `+ use<>`; en la declaración de un método de trait, `+ use<Self>`; en el `impl`, `use<>`) → la 2024 captura todos los parámetros de tipo y de lifetime en ámbito (RFC 3498) y un iterador que solo cuenta bytes retiene el préstamo de la entrada. Lint `impl_trait_overcaptures`. ≥1.82, ed. 2024.
- **R-16** `async fn` en un trait público → declara `fn f(&self) -> impl Future<Output = T> + Send;` (el impl puede seguir escribiendo `async fn`) o usa `trait-variant`; `async-trait` solo si hace falta `dyn` → el futuro de un `async fn` nativo no es `Send` por defecto y el trait no es dyn compatible. ≥1.75.

## Decidir

| Necesidad | Elección |
|---|---|
| Un tipo relacionado por implementador | Tipo asociado (`Iterator::Item`) |
| Varios tipos relacionados para el mismo implementador | Parámetro del trait (`From<A>`, `From<B>`) |
| Elemento que toma prestado del iterador | GAT (≥1.65) con `where Self: 'a`; antes prueba `chunks`/`windows` |
| Tamaño fijo conocido en compilación | `const N: usize` (≥1.51) |
| Tamaño decidido en ejecución, o derivado (`N + 1`) | `Vec`/slice, o dos parámetros const con `const { assert!(M == N + 1) }` (≥1.79) |
| Devolver iterador o closure sin nombrarlo | `-> impl Trait` (un único tipo concreto) |
| Tipos distintos según la rama | `Box<dyn Trait>` o `Either` |
| Método de trait que devuelve `impl Trait` o es `async` | RPITIT (≥1.75), con `+ Send` explícito si cruza hilos |
| Trait asíncrono usado como `dyn` | `async-trait` (boxea) o un enum |
| Marcador de tipo sin datos | `PhantomData<fn() -> S>` (`Send + Sync`, covariante) |
| Marcador que debe ser invariante en `T` | `PhantomData<fn(T) -> T>` |
| Protocolo con estados conocidos en compilación | Typestate; con el estado en ejecución, un `enum` |
| Garantizar `Send`/`Sync` de un tipo público | `const _: () = assert_send_sync::<T>();` |
| `Send` pero `!Sync` (o `!Unpin`) en estable | Campo `PhantomData<Cell<()>>` (o `PhantomPinned`); `impl !Send` es **[nightly]** |
| Llamadores que necesitarán turbofish | Genérico con nombre `<S: AsRef<str>>`, no `impl Trait` en argumento |
| `Result<T, !>` | Con `rust-version` ≥1.100; si no, `Infallible` (alias de `!` desde 1.100) |

## Versiones que cambian la elección

- ≥1.51 const generics; ≥1.63 turbofish con `impl Trait` en argumento; ≥1.65 GATs.
- ≥1.75 RPITIT y `async fn` en traits; ≥1.79 `const { .. }` en expresión.
- ≥1.81 `#[expect(..)]`; ≥1.82 `use<..>` y patrones irrefutables con tipos vacíos.
- ≥1.85 closures async y `AsyncFn*`; ≥1.89 `[u8; _]`; ≥1.100 `!` como tipo.
- Con un `rust-version` menor, evita lo que esté por encima y usa la alternativa de la tabla (tipos concretos, `Box<dyn ..>`, `Infallible`).

## Gotchas

- `use<Self>` va solo en la declaración del trait; en el `impl` da E0799. Escribe `use<>`.
- Tras migrar a 2024, un `+ '_` sobrante o un «borrowed value does not live long enough» en un iterador devuelto es captura de más: `use<..>`, no `.clone()`.
- `PhantomData<T>` en un wrapper `unsafe` que muta `T` por puntero crudo lo deja covariante: debe ser `PhantomData<fn(T) -> T>`. `PhantomData<S>` con `S` no `Send` contagia la restricción.
- Un `Foo<'long>` que no pasa donde se espera `Foo<'short>` es invariante: busca `Cell`, `&mut T` o `fn(&'a T) -> &'a T` en un campo.
- Bounds en el struct (`struct W<T: Display>`) se repiten en cada `impl` y quitarlos rompe la API: ponlos en los `impl`.
- `T: 'static` significa «sin préstamos no estáticos», no «inmortal». `thread::spawn` y `tokio::spawn` exigen `'static + Send`; `thread::scope`, solo `Send`.
- Futuro `!Send`: un `Rc`, un borrow de `RefCell` o un `MutexGuard` de std vivo a través de un `.await`. Acorta el ámbito con un bloque o usa `tokio::sync::Mutex`.
- `async fn` en un `pub trait` dispara `async_fn_in_trait`. Decide: `+ Send` explícito, o `#[expect(async_fn_in_trait)]` (≥1.81) documentando que el futuro no es `Send`.
- `const { assert!(..) }` en un genérico se evalúa al instanciar: sin instancia con el valor malo no hay error.
- `{ N + 1 }` o `[T; N * 2]` con `N` genérico no compilan en estable: `generic_const_exprs` y los generic const arguments son **[nightly]**.
- Son **[nightly]** (E0658 en estable): `adt_const_params`, `associated_type_defaults`, TAIT, negative impls y RTN (`T: Trait<f(..): Send>`). `never_type` ya no (≥1.100).
- Con `rust-version < 1.100`, `Result<T, !>` no compila: usa `Infallible`. Desde 1.100 el fallback del never type es `!` en todas las ediciones: si algo inferido como `()` falla, anota con turbofish.
- `impl Trait` en argumento no admite turbofish del parámetro anónimo (sí de los explícitos, desde 1.63).
- No generalices por adelantado: tipos concretos hasta el segundo uso real; un GAT es una herramienta cara.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-TIP-03 | CRITICAL | `cargo clippy -- -W clippy::undocumented_unsafe_blocks` | hay `unsafe impl Send/Sync` sin `// SAFETY:` |
| CR-TIP-04 | CRITICAL | `const _: () = assert_send_sync::<T>();` | un tipo público que debe ser `Send + Sync` no tiene la aserción y un cambio de campo lo vuelve `!Send` |
| CR-TIP-08 | WARNING | revisión manual: bounds en `struct W<T: ..>` que la definición no usa (clippy no los detecta) | el struct lleva bounds que su definición no exige |
| CR-TIP-09 | WARNING | revisión | un `pub trait` tiene `async fn` sin decisión documentada sobre `Send`, o un `Box<dyn Trait>` cruza hilos sin `+ Send`/`+ Sync` |
| CR-TIP-11 | WARNING | con el crate aún en 2021, `cargo fix --edition` o `-W rust_2024_compatibility`; en 2024 la lint no avisa: revisión manual de cada `-> impl Trait` que devuelve un iterador o closure | un `-> impl Trait` con `+ '_` o captura sobrante no lleva `use<..>` donde hace falta |
| CR-TIP-13 | WARNING | revisión; `rust-version` en `Cargo.toml` | hay `!` o `Result<T, !>` con `rust-version < 1.100` (usa `Infallible`) |
| CR-TIP-15 | SUGGESTION | revisión | un typestate con marcadores `pub` sin sellar, o un trait público que solo implementa el crate sin sellar, en una API que va a evolucionar |

## Referencias

- [references/genericos-const.md](references/genericos-const.md): bounds, HRTB, tipo asociado o parámetro, GATs y límites de los const generics con sus alternativas estables. Ábrelo al diseñar un trait o un tipo genérico.
- [references/impl-trait-async.md](references/impl-trait-async.md): captura en 2024, `use<..>`, RPITIT y `async fn` en traits con `Send`. Ábrelo al devolver `impl Trait` o declarar un trait asíncrono.
- [references/varianza-send-typestate.md](references/varianza-send-typestate.md): tabla de `PhantomData`, auto traits, never type y cuándo usar typestate. Ábrelo ante un error de varianza, de `Send` o al diseñar estados.
- [references/ejemplos.md](references/ejemplos.md): código compilado y contrastes que no compilan, con el error esperado. Ábrelo para copiar una forma exacta.

## Skills hermanas

- `rust-traits`: definición de traits, derive, conversiones, coherencia y `dyn` frente a genéricos.
- `rust-patterns`: newtype, builder, guards y estados como patrones, y sus anti-patrones.
- `rust-async`: `Future`, `Pin`, tokio y cancelación, más allá de los bounds `Send`.
- `rust-ownership`: lifetimes y préstamos que subyacen a la captura y a la varianza.
