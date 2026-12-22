# Ediciones y migración a la 2024

Una edición es un opt-in por crate (`edition` en `Cargo.toml`): crates de ediciones distintas se enlazan en el mismo árbol, comparten compilador y `std`, y solo cambia cómo se lee tu crate. Por eso se migra crate a crate.

| Edición | Desde | Condiciona |
|---|---|---|
| 2015 | 1.0 | es la que Cargo asume si falta `edition` |
| 2018 | 1.31 | `async`/`await`/`dyn`/`try` reservadas; rutas `crate::`; NLL |
| 2021 | 1.56 | capturas disjuntas en cierres; `IntoIterator` de arrays por valor; `TryFrom`/`TryInto`/`FromIterator` en el prelude; resolver 2 |
| 2024 | 1.85 | la de todo código nuevo (tabla siguiente) |
| siguiente | — | sin nombre ni fecha (sin verificar); `rustc` acepta `future`, inestable |

## Qué trae la 2024

| Cambio | Efecto | Lint (grupo `rust-2024-compatibility`) |
|---|---|---|
| RPIT captura todos los lifetimes en alcance | `fn f(x: &T) -> impl Trait` retiene el préstamo; `use<..>` lo recorta | `impl_trait_overcaptures` |
| Temporales de `if let` se sueltan antes del `else` | evita deadlocks con `Mutex` y `RefCell` | `if_let_rescope` |
| Temporales de la expresión final se sueltan antes que las locales | desaparecen errores «does not live long enough» | `tail_expr_drop_order` |
| `unsafe extern`; `#[unsafe(no_mangle)]`, `#[unsafe(export_name)]`, `#[unsafe(link_section)]` | el compilador sabe qué es superficie `unsafe` | `missing_unsafe_on_extern`, `unsafe_attr_outside_unsafe` |
| `unsafe_op_in_unsafe_fn` es warn | `unsafe fn` ya no es un bloque `unsafe` implícito | `unsafe_op_in_unsafe_fn` |
| Referencias a `static mut` denegadas | `Mutex`, atomics, `LazyLock` o `&raw` | `static_mut_refs` |
| `env::set_var`/`remove_var` son `unsafe` | carrera con hilos que leen el entorno | `deprecated_safe_2024` |
| `gen` reservada; `expr` en macros acepta `const {}` y `_` (`expr_2021` conserva lo anterior); `Box<[T]>` itera por valor; `Future`/`IntoFuture` en el prelude | pequeñas rupturas de nombres | `keyword_idents_2024`, `edition_2024_expr_fragment_specifier`, `boxed_slice_into_iter`, `rust_2024_prelude_collisions` |
| Cargo: resolver 3; rustfmt con style edition 2024 | selección de versiones según `rust-version` | — |

Las closures async y `AsyncFn*` (1.85) no dependen de la edición; `Future`/`IntoFuture` en el prelude sí.

## Procedimiento (2021 a 2024)

1. Commit limpio: `cargo fix` se niega a tocar un árbol sucio (`--allow-dirty` solo en ramas locales desechables).
2. Toolchain stable ≥1.85 (mejor la actual) y `cargo test --workspace` en verde.
3. `cargo update`: algunas macros procedurales y build scripts fallan con ediciones nuevas hasta actualizar.
4. `cargo fix --edition --workspace` (añade `--all-features` si hay código tras features). Lo que no es machine-applicable sale como warning y se arregla a mano.
5. Cambia `edition = "2024"` (en un workspace, `[workspace.package] edition = "2024"` y `edition.workspace = true` en cada miembro) y fija `rust-version = "1.85"` o más.
6. `cargo build && cargo test && cargo clippy --all-targets -- -D warnings`.
7. `cargo fmt` en un commit aparte; añádelo a `.git-blame-ignore-revs`.
8. Los doctests no se migran solos: revisa `cargo test --doc`.
9. Opcional, otro commit: `cargo fix --edition-idioms`.

Para ver el riesgo antes: `cargo clippy -- -W rust-2024-compatibility`.

## Casos de juicio humano

- `if_let_rescope` y `tail_expr_drop_order`: el arreglo automático puede añadir un `let` intermedio que conviene reescribir; acortar temporales cambia el orden de `Drop` de guards (`MutexGuard`, `RefMut`, `DropGuard`).
- `static_mut_refs`: elige el reemplazo concurrente (`Atomic*`, `Mutex`, `LazyLock`).
- `unsafe_op_in_unsafe_fn`: delimita con bloques `unsafe` y un comentario `SAFETY` qué operación lo es.
- `set_var`: casi siempre debe desaparecer; pasa la configuración por argumentos.

## Cambio silencioso en ediciones antiguas (≥1.100)

El fallback de inferencia del never type pasa de `()` a `!` en todas las ediciones. Es raro, pero puede aparecer como código inalcanzable o un error al ignorar un resultado genérico. Es una razón más para migrar.
