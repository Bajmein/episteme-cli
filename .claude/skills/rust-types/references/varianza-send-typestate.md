# Varianza, `PhantomData`, auto traits, `!` y typestate

Verificado en diciembre de 2026 con Rust 1.100.1 (edición 2024).

## `PhantomData` y varianza

Un parámetro que no aparece en ningún campo es error. `PhantomData<T>` (tamaño cero) lo declara «como si» hubiera un `T`, con tres efectos: varianza, drop check y auto traits.

| Marcador | Varianza en `T` | Drop check | Auto traits |
|---|---|---|---|
| `PhantomData<T>` | covariante | posee un `T` | las de `T` |
| `PhantomData<&'a T>` | covariante en `'a` y `T` | no posee | las de `&T` |
| `PhantomData<&'a mut T>` | covariante en `'a`, invariante en `T` | no posee | las de `&mut T` |
| `PhantomData<fn(T)>` | contravariante | no posee | `Send + Sync` |
| `PhantomData<fn() -> T>` | covariante | no posee | `Send + Sync` |
| `PhantomData<*const T>` | covariante | no posee | ni `Send` ni `Sync` |
| `PhantomData<Cell<T>>` | invariante | posee | `Send` si `T: Send`, nunca `Sync` |
| `PhantomData<fn(T) -> T>` | invariante | no posee | `Send + Sync` |

- Marcadores de estado, unidades e ids tipados: `PhantomData<fn() -> S>`. Con `PhantomData<S>` y un `S` no `Send`, la restricción se contagia.
- Covariantes: `&'a T`, `Box<T>`, `Vec<T>`, `fn() -> T`. Invariantes en `T`: `&mut T`, `*mut T`, `Cell`, `RefCell`, `UnsafeCell`. Contravariante: `fn(T)`.
- Si `&mut T` fuera covariante podrías degradar un `&mut &'static str` a `&mut &'local str`, escribir una referencia local y dejar un puntero colgante.
- Un `Foo<'long>` que no pasa donde se espera `Foo<'short>`: casi siempre hay un `Cell`, `&mut T` o `fn(&'a T) -> &'a T` en un campo.
- Un wrapper `unsafe` que muta `T` por puntero crudo con `PhantomData<T>` queda covariante cuando debe ser invariante: `PhantomData<fn(T) -> T>` o `PhantomData<Cell<T>>`. Con `*mut T` propio, añade `PhantomData<T>` para el drop check y la propiedad.

## `Send`, `Sync`, `Unpin`

- `Send`: se puede mover a otro hilo. `Sync`: `&T` se puede compartir (`T: Sync` equivale a `&T: Send`). Son auto traits: se derivan si todos los campos los cumplen. Implementarlos a mano es `unsafe impl` con `// SAFETY:`.
- `!Send` o `!Sync` típicos: `Rc` (ninguno), `Cell` y `RefCell` (`Send` si `T: Send`, nunca `Sync`), punteros crudos (ninguno), `MutexGuard` (`!Send`). `Arc<T>` es `Send + Sync` solo si `T` lo es. `Mutex<T>: Sync` si `T: Send`.
- `thread::spawn` y `tokio::spawn` exigen `'static + Send`; `thread::scope`, solo `Send`.
- Futuro `!Send`: un `Rc`, un borrow de `RefCell` o un `MutexGuard` de std vivo a través de un `.await`. Acorta el ámbito con un bloque antes del `.await` o usa `tokio::sync::Mutex` si el bloqueo debe cruzarlo.
- Contrato verificable: `const fn assert_send_sync<T: Send + Sync>() {}` y `const _: () = assert_send_sync::<MiTipo>();`. Los auto traits son parte de la API.
- `Unpin`: casi todo lo es; los futuros de `async` no. `PhantomPinned` quita `Unpin`.
- `impl !Send for X {}` es `[nightly]`. En estable: campo `PhantomData<*const ()>` o `PhantomData<Rc<()>>` (quitan `Send` y `Sync`) o `PhantomData<Cell<()>>` (conserva `Send`, quita `Sync`).
- Pide `T: Send` solo donde el valor cruza hilos; `Send + Sync + 'static` por costumbre bloquea usos legítimos.

## Never type e `Infallible`

- `-> !` es estable desde siempre y coerciona a cualquier tipo.
- `!` en cualquier posición (`Result<T, !>`, `Box<!>`) es estable desde **1.100**; antes, `[nightly]`. Desde 1.100 `Infallible` es un alias de `!`: son intercambiables. La std conserva `Infallible` en sus firmas.
- En un crate con `rust-version < 1.100`, usa `Infallible`, no `!`. `Result<T, !>` pesa lo mismo que `T`.
- Patrón irrefutable con tipos vacíos (≥1.82): `let Ok(x) = r;` sin brazo `Err`.
- Fallback: desde 1.100 el tipo inventado para una coerción never-to-any es `!` en todas las ediciones (antes, `()` en 2015-2021). Si algo antes inferido como `()` ahora falla, anota con turbofish (`f::<()>()?`). El lint `never_type_fallback_flowing_into_unsafe` es `deny` por defecto.
- En código de aplicación casi nunca hace falta; aparece en genéricos sobre `Result<_, E>`.

## Typestate

Estado en un parámetro de tipo; cada transición consume `self` y devuelve el nuevo estado.

- Sí: protocolos con pocos estados y orden fijo, estado conocido en compilación (conexiones, builders con campos obligatorios).
- No: estado decidido en ejecución (usa un `enum`) ni muchos estados combinables (explosión de impls).
- Evolución: con marcadores públicos que los usuarios nombran, añadir un estado es incompatible. Sella el trait de estados (patrón `private::Sealed`).
- Newtype acompañante: unidades (`Qty<M>` frente a `Qty<Ft>`) con `PhantomData<fn() -> U>` y `From` explícito entre ellas.
