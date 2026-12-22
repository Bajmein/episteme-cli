# `impl Trait`, captura de lifetimes, RPITIT y `async fn` en traits

Verificado en diciembre de 2026 con Rust 1.100.1 (edición 2024). Confirma la versión actual de `trait-variant` y `async-trait` antes de añadirlos (`#[trait_variant::make(Send)]` compila con `trait-variant` 0.1.3).

## En argumento

- `fn f(x: impl Display)` (≥1.26) es un genérico anónimo. Desde 1.63 admite turbofish solo de los genéricos explícitos, no del anónimo.
- Si los llamadores van a necesitar turbofish, declara un genérico con nombre (`<S: AsRef<str>>`). La lint `clippy::impl_trait_in_params` (`restriction`, no por defecto) lo vigila en librerías públicas.

## En retorno (RPIT)

- El tipo concreto es opaco para el llamador pero único: sin `Box`, sin vtable. Solo puede haber un tipo concreto: `if c { a.iter() } else { b.iter().rev() }` no compila. Usa `Either` (crate `either`) o `Box<dyn Iterator>`.
- `impl` si hay un único tipo y el llamador no necesita nombrarlo; `Box<dyn>` si hay varios o debe guardarse en un campo.

## Captura en la edición 2024 (RFC 3498)

- En 2021, `-> impl Trait` capturaba solo los tipos genéricos y los lifetimes nombrados en los bounds (de ahí `+ '_`). En **2024 captura todos** los parámetros de tipo y de lifetime en ámbito.
- Para excluir: captura precisa `use<..>` (≥1.82; existe también en 2021). `use<>` no captura nada; `use<'a>` solo `'a`; `use<T>` solo `T`; `use<'a, T>` ambos.
- Síntoma tras migrar: «borrowed value does not live long enough» o un préstamo que impide liberar o mutar la entrada mientras vive el iterador. La lint `impl_trait_overcaptures` solo avisa en la migración desde 2021, no en código ya en 2024. `cargo fix --edition` inserta los `use<..>` necesarios.
- En la declaración de un método de trait (RPITIT) la lista debe incluir `Self` (`+ use<Self>`). En el `impl` concreto `Self` es un alias y nombrarlo da E0799: escribe `use<>` o los parámetros del impl.

## RPITIT (≥1.75)

Un método de trait puede devolver `impl Trait`; cada impl devuelve un tipo distinto. El trait **no es dyn compatible**. Reemplaza la mayoría de los `Box<dyn Iterator>` de antes.

## `async fn` en traits (≥1.75)

Es RPITIT con `impl Future`.

- El futuro devuelto **no es `Send` por defecto**. El llamador genérico no puede exigir `Send` sobre él, así que `tokio::spawn` no compila.
- Solución estable: declarar en el trait `fn load(&self) -> impl Future<Output = T> + Send;`; cada impl puede escribir `async fn load(..)`. Alternativa: `#[trait_variant::make(Send)]`.
- Un `pub trait` con `async fn` dispara la lint `async_fn_in_trait`. En un trait interno que no necesita `Send`: `#[expect(async_fn_in_trait)]` (≥1.81); con `#[allow]`, documenta que el futuro no es `Send`.
- Para `dyn`, no vale el nativo: crate `async-trait` (boxea cada futuro) o un enum.
- `[nightly]`: *return type notation* (`T: Trait<load(..): Send>`, RFC 3654) no está estabilizada.
- Closures async (`async || {}`) y `AsyncFn`, `AsyncFnMut`, `AsyncFnOnce`: ≥1.85.

## Posiciones sin soporte estable

`impl Trait` en `let`, en campos de struct y en tipos asociados es `[nightly]` (TAIT). Para un campo: genérico del struct, `Box<dyn ..>` o un newtype manual.
