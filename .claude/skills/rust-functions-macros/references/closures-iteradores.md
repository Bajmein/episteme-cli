# Closures e iteradores: detalle

Verificado en diciembre de 2026 (Rust 1.100, edición 2024). Versiones de crates: `itertools` 0.16.0 (confirma la actual en crates.io).

## Closures

- Función nombrada: tipo de tamaño cero; pasada a un parámetro genérico se monomorfiza e inlinea. `fn(i32) -> i32` es un puntero (una palabra, sin capturas) y solo aparece al coaccionar. Una closure sin capturas coacciona a `fn`; un `fn` item (`f64::powf`, `str::len`) implementa `Fn`.
- `Fn: FnMut: FnOnce`. Qué trait implementa una closure lo decide lo que el cuerpo hace con las capturas, no `move`.
- Cota del parámetro, la más débil que sirva: `FnOnce` si llamas una vez (`Option::unwrap_or_else`), `FnMut` si llamas en bucle (`Iterator::map`, `Vec::retain`), `Fn` solo para llamadas desde varios hilos a la vez o por `&self`. Para hilos: `F: Fn(..) + Send + Sync + 'static`.
- Al devolver, expón el trait más informativo que puedas sostener (`impl Fn` mejor que `impl FnOnce`).
- Guardar closures en un `struct`: genérico `F: Fn(..)` (sin coste) y `Box<dyn Fn(..)>` solo si conviven tipos distintos.
- `move`: toma propiedad (copia si `Copy`; mutar la copia no cambia el original). Obligatorio al devolver la closure o enviarla a otro hilo o tarea (E0373). Con `Rc`/`Arc`, clona antes del `move`.
- Capturas disjuntas (2021+): la closure toma `cfg.factor`, no `cfg`. Aparte, desde 1.94 la captura alrededor de patrones es más precisa: una closure no `move` que antes capturaba una variable entera por valor puede capturar solo una parte por valor y el resto por préstamo (cambia el momento del `Drop` o provoca errores del borrow checker). Llamar `self.helper()` captura `self` entero: extrae los campos a locales antes.
- Closures async (≥1.85): `async |x| …` con `AsyncFn`/`AsyncFnMut`/`AsyncFnOnce` (en el prelude). El futuro puede tomar prestado de la closure; `|x| async move { … }` no. Más sobre async en `rust-async`.
- Sin garantía de *tail-call optimization*: el recorrido profundo se escribe con bucle y pila explícita (`Vec`) o con límite de profundidad; desbordar la pila aborta el proceso.

## Iteradores

- `Iterator` exige `Item` y `next`; el resto son adaptadores perezosos y consumidores. `for x in e` llama a `IntoIterator::into_iter(e)`; `.collect::<B>()` usa `FromIterator`.
- `.iter()` da `&T`, `.iter_mut()` `&mut T`, `.into_iter()` `T`. `array.into_iter()` es por valor desde 2021. `Box<[T]>`: `IntoIterator` por valor desde 1.80, pero el método `.into_iter()` solo resuelve por valor desde la edición 2024 (antes `&T`; lint `boxed_slice_into_iter`).
- `collect` es polimórfico: `Vec`, `String`, `HashMap`, `BTreeSet`, `Result<Vec<T>, E>`, `Option<Vec<T>>` (corta en el primer `Err`/`None`). Anota el destino o usa turbofish.
- `zip` trunca en silencio al más corto: valida longitudes si deben coincidir.
- `try_fold` devuelve `Result`, `Option` o `ControlFlow` y corta sin estado externo; `fold` recorre todo. `Chain`, `FlatMap` y slices lo sobrescriben con bucles internos.
- `DoubleEndedIterator` (`rev`, `next_back`), `ExactSizeIterator` (`len` en O(1)), `FusedIterator`. Implementa `size_hint` si conoces la cota: `collect` preasigna.
- Slices: `windows(n)`, `chunks(n)`, `chunks_exact(n)`, `array_windows::<N>()` (≥1.94), `as_chunks` (≥1.88), `split_first`, `split_at`. Reemplazan índices manuales.
- Fuentes: `iter::once`, `repeat`, `repeat_with`, `successors`, `from_fn`. `peekable` con `next_if` y `next_if_map` (≥1.94). Borrar mientras iteras: `Vec::retain`, `Vec::extract_if` (≥1.87), `HashMap::extract_if` (≥1.88).
- Rangos nuevos `core::range::{Range, RangeInclusive, …}`: `Copy`, `IntoIterator` sin ser `Iterator` (`RangeInclusive` ≥1.95; `Range`, `RangeFrom`, `RangeToInclusive` ≥1.96).
- Devolver iteradores: `-> impl Iterator<Item = T>` (en 2024 captura los lifetimes de los argumentos; en 2021 añade `+ '_`) o `Box<dyn Iterator<Item = T> + '_>` si las ramas tienen tipos distintos.
- Una cadena sin `collect` intermedio no asigna. `clippy::needless_collect` es nursery: actívalo en `[lints.clippy]`.
- `sum`/`product` de enteros: overflow comprobado en debug, envuelve en release salvo `overflow-checks`; usa `checked_*`/`saturating_*` si importa.
- `f64` no es `Ord`: `max_by(f64::total_cmp)` (NaN positivo ordena por encima de todo) en lugar de `partial_cmp().unwrap()`.
- Desde 1.101, `Iterator::min`/`max` (y `_by_key`) usan métodos de `Ord` distintos: no dependas de qué elemento gana en empates si tu `Ord` es inconsistente.
- Prefiere `for` cuando propagas errores con `?` desde varios puntos, usas `break`/`continue` con etiquetas o actualizas varias estructuras mutables: es más claro y evita pelear con el borrow checker.
- `itertools` (`join`, `sorted`, `group_by`, `tuple_windows`): opcional; agota `std` primero.

## Option y Result sin dogma

- Combinador cuando cabe en una línea (`map`, `and_then`, `ok_or_else`, `unwrap_or_else`, `map_or`, `filter`, `transpose`, `flatten`); `match` o `let … else` cuando hay efectos o más de dos pasos.
- Novedades: `Result::flatten` (≥1.89); `bool::ok_or`/`ok_or_else` y `map_or_default` (≥1.98).
- `let` sin `mut` por defecto; estado mutable acotado en un `struct` con `&mut self`. `for_each` solo al final de una cadena.
