---
name: rust-functions-macros
description: "Closures (Fn, FnMut, FnOnce, move), iteradores (collect, try_fold, windows), pattern matching (let else, let chains, match) y macros (macro_rules!, derive, proc-macro) en Rust 2024. Úsala al escribir o revisar estas piezas. No cubre préstamos (rust-ownership) ni traits (rust-traits)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---

# rust-functions-macros

Cómo escribir y componer closures, iteradores, patrones y macros en Rust (edición 2024, Rust 1.100 como línea base) sin pagar costes en ejecución.
Cubre la elección de cota de closure, el pipeline de iteradores, la exhaustividad de `match` y la escalera función → genérico → `macro_rules!` → proc-macro.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- Parámetro invocable → pide la cota más débil que sirva: `impl FnOnce` si lo llamas una vez, `impl FnMut` si lo llamas en bucle, `impl Fn` solo si lo llamas desde varios hilos a la vez o por `&self`. Motivo: una cota más fuerte rechaza closures válidas.
- Closure que sale de la función o va a otro hilo o tarea → `move` (sin él, E0373). Con `Rc`/`Arc`, clona antes del `move`. `move` no cambia qué trait implementa la closure.
- Devolver closures → `-> impl Fn(..)` si hay un solo tipo concreto; `Box<dyn Fn(..)>` con alias `type` solo si ramas distintas o almacenamiento heterogéneo.
- Closure que toca I/O async y debe prestar de sus capturas → `AsyncFn*` y `async |x| …` (≥1.85); `|x| async move { … }` no puede expresarlo.
- Closure dentro de un método con `&mut self` → extrae a locales los campos que usa antes de la closure: `self.helper()` captura `self` entero (E0500 si la closure muta, E0502 si solo lee y luego mutas `self`).
- Transformar, filtrar o agregar → cadena de adaptadores + consumidor, sin `collect` intermedio. Efectos o salida temprana con varios `?` o `break` etiquetados → `for`.
- Nunca `.map(..)` solo por su efecto: es perezoso y no corre. Usa `for`, `extend` o `for_each` al final de la cadena.
- Operación falible sobre una secuencia → `collect::<Result<Vec<_>, _>>()` o `try_fold`; no `unwrap` en medio de la cadena.
- Índices manuales sobre slices → `iter`, `windows`, `chunks_exact`, `array_windows` (≥1.94) o `as_chunks` (≥1.88).
- Iterador propio que conoce su tamaño → implementa `size_hint` (y `FusedIterator`, `DoubleEndedIterator`, `ExactSizeIterator` si procede) para que `collect` preasigne.
- Devolver un iterador → `-> impl Iterator<Item = T>` (2024 captura lifetimes; en 2021 añade `+ '_`); `Box<dyn Iterator>` solo con ramas de tipos distintos.
- `match` sobre un enum propio que crecerá → lista las variantes; `_ =>` apaga la exhaustividad. Si el comodín es deliberado, comenta por qué.
- Camino feliz con `Option`/`Result` → `let … else` (≥1.65). Condiciones encadenadas → let chains (≥1.88, solo edición 2024) o `if let` guard en `match` (≥1.95), no `if` anidados.
- Edición 2024: en patrones bajo `match &v` quita `ref`, `mut` y `&` explícitos (`rust_2024_incompatible_pat`).
- `macro_rules!` → enlaza cada `$x:expr` a un `let` dentro de un bloque; si aparece dos veces en la expansión, se evalúa dos veces. Acepta coma final con `$(,)?`.
- Macro exportada → `#[macro_export]`, rutas con `$crate::` y `::std::` o `::core::`, nunca relativas.
- Proc-macro → solo si función, genérico, trait o `macro_rules!` corta no bastan. Errores con `compile_error!` o `syn::Error::to_compile_error()` y el `Span` culpable; jamás `panic!`/`unwrap` sobre entrada del usuario ni disco o red en la expansión.

## Decidir

| Necesidad | Elige |
|---|---|
| Invocable llamado una vez / en bucle | `impl FnOnce` / `impl FnMut` |
| Invocable compartido entre hilos | `F: Fn(..) + Send + Sync + 'static` |
| Devolver una closure / varias distintas | `impl Fn(..)` / `Box<dyn Fn(..)>` con alias |
| Callback con I/O async | `impl AsyncFn(..)` (≥1.85) |
| Transformar o filtrar una colección | adaptadores + `collect` o `sum` |
| Transformar con error y corte temprano | `collect::<Result<_, _>>()` o `try_fold` |
| Efectos o salir pronto con `?` | `for` + `break` o `?` |
| Camino feliz sin sangría | `let … else` |
| Condiciones encadenadas | let chains (2024) o `if let` guard (≥1.95) |
| Repetir `impl` por tipos sin trait común | `macro_rules!` (genéricos primero) |
| Derivar un trait por campos | `derive` procedural con `syn` y `quote` |
| DSL validado al compilar | proc-macro función-like |

## Gotchas

- `zip` trunca en silencio al más corto; valida longitudes si deben coincidir.
- `collect` sin destino: «type annotations needed». Anota la variable o usa `::<Vec<_>>`.
- Un iterador consumido no se reutiliza: `.clone()` si es barato, o recoge una vez.
- `f64` no es `Ord`: `max_by(f64::total_cmp)`, no `partial_cmp().unwrap()`. NaN positivo ordena por encima de todo.
- `sum` de enteros envuelve en release y entra en pánico en debug; usa `checked_*` o `saturating_*` si importa.
- `_x` mueve y retiene; `_` no enlaza. `let _ = mutex.lock()` no protege; `let _g = mutex.lock()` sí.
- Migrar a 2024 cambia el orden de `Drop` de los temporales de `if let` (se sueltan antes del `else`). `cargo fix --edition` detecta los casos.
- `boxed_slice.into_iter()` da `&T` hasta 2021 y `T` en 2024.
- Let chains no compilan en 2021: dependen del alcance de temporales de 2024.
- Sin *tail-call optimization*: el recorrido profundo con recursión desborda la pila y aborta. Usa bucle con `Vec` como pila o un límite de profundidad.
- Macros: `$crate` apunta a la raíz del crate; la función que llama debe estar allí o reexportada. Sin `#[macro_export]`, la macro vale solo tras su definición, dentro del módulo.
- Una `matches!` propia puede ser ambigua con la de `std` desde 1.94: impórtala explícita.
- Depurar macros: `cargo expand` y `trace_macros!` exigen nightly **[nightly]**; en estable, un test con valores concretos y `trybuild` para lo que no debe compilar.
- Una proc-macro ejecuta código arbitrario en la máquina de quien compila: audítala como código de `build`.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-FUN-01 | WARNING | revisión | La cota de la closure es más fuerte de lo necesario (`FnOnce` < `FnMut` < `Fn` en exigencia) o hay `Box<dyn Fn>` donde bastaba `impl Fn`. |
| CR-FUN-02 | WARNING | `cargo clippy --all-targets -- -D warnings` (`unused_must_use`, `map_unit_fn`, `needless_range_loop`; `clippy::option_map_unit_fn` en `Option`) | Hay `.map(..)` solo por su efecto o un bucle por índice sobre un slice. |
| CR-FUN-03 | WARNING | `cargo clippy -- -W clippy::wildcard_enum_match_arm` (restriction) | Un `match` con `_ =>` sobre un enum propio sin justificación. |
| CR-FUN-04 | SUGGESTION | revisión | Hay `unwrap()` en medio de una cadena de iteradores en vez de `collect::<Result<_, _>>()` o `try_fold`. |
| CR-FUN-05 | WARNING | revisión; `trybuild` | Una macro usa rutas relativas en vez de `$crate::` o `::std::`, o evalúa dos veces un `$x:expr`. |
| CR-FUN-06 | WARNING | revisión | Una proc-macro hace `panic!` sobre entrada del usuario o accede a disco o red al expandir, o se usa donde bastaban genéricos o `macro_rules!`. |
| CR-FUN-07 | WARNING | revisión; `cargo clippy -- -W clippy::needless_collect` (nursery) | Un `zip` asume longitudes iguales sin validarlas, o hay un `.collect()` intermedio innecesario antes de otra cadena. |

## Referencias

- [references/closures-iteradores.md](references/closures-iteradores.md): cotas, `move`, capturas disjuntas, `AsyncFn`, adaptadores, `size_hint`, rangos nuevos, `Option`/`Result`. Ábrelo al elegir cotas o escribir un iterador propio.
- [references/patrones-macros.md](references/patrones-macros.md): let chains, `if let` guard, ergonomía 2024, higiene de macros, fragmentos 2024, proc-macros, `trybuild`. Ábrelo al escribir o revisar una macro o un patrón no trivial.
- [references/ejemplos.md](references/ejemplos.md): closures, iteradores y esqueleto de proc-macro, con contrastes ❌/✅ compilados. Ábrelo para copiar una forma probada.
- [references/ejemplos-patrones-macros.md](references/ejemplos-patrones-macros.md): patrones y `macro_rules!` con contrastes ❌/✅. Ábrelo para copiar una macro higiénica o un `match` moderno.

## Skills hermanas

- `rust-ownership`: préstamos, lifetimes y mutabilidad interior tras errores E0373, E0500 o E0502.
- `rust-traits`: traits, derive, conversiones y `dyn` frente a genéricos.
- `rust-async`: futuros, tokio y closures async en tareas y `select!`.
- `rust-testing`: clippy, `trybuild`, proptest y CI.
