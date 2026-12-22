# Pattern matching y macros: detalle

Verificado en diciembre de 2026 (Rust 1.100, edición 2024). Versiones de crates: `syn` 3.0.10, `quote` 1.0.47, `proc-macro2` 1.0.107, `trybuild` 1.0.128, `cargo-expand` 1.0.130 (confirma la actual en crates.io).

## Pattern matching

- Los patrones viven en `let`, parámetros, `match`, `if let`, `while let`, `for` y `matches!`. `match` exige exhaustividad; una guarda `if` se asume que puede fallar, así que un brazo con guarda no cuenta.
- Evita `_ =>` en enums propios que crecerán: al añadir una variante, el compilador deja de avisar. Si el comodín es deliberado, comenta por qué (`clippy::wildcard_enum_match_arm`, restriction).
- `let … else` (≥1.65): el `else` debe divergir (`return`, `continue`, `break`, `panic!`).
- Let chains (≥1.88, solo edición 2024): `if let A = x && let B = y && cond`. Dependen del nuevo alcance de temporales de `if let`, que suelta los temporales del escrutado antes del `else` (no retiene `MutexGuard` ni `RefCell::borrow()`). Migrar a 2024 puede cambiar el orden de `Drop`; `cargo fix --edition` detecta los casos.
- `if let` guard en `match` (≥1.95): `Some(p) if let Some(b) = cfg.get("x") && p > *b => …`.
- Formas: estructuras, tuplas, rangos (`0..=12`, `65..`), alternativas (`A | B`), `@` (`n @ 18..=64`), slice patterns (`[first, .., last]`, `[a, b, rest @ ..]`), `&x`, `..`.
- `_x` enlaza (y mueve); `_` no enlaza. `let _ = guard;` suelta ya; `let _g = guard;` retiene.
- Match ergonomics y 2024: en un patrón con modo por defecto (`match &v { Some(x) => … }`) no escribas `ref`, `mut` ni `&` explícitos (`rust_2024_incompatible_pat`). El viejo `if let Some(mut x) = &opt` creaba un `mut x: &T`.
- `#[non_exhaustive]` en enums y structs públicos obliga a los crates externos a incluir `_ =>`.
- `matches!(v, patrón if guarda)` da `bool`. En tests, `std::assert_matches!(v, patrón if guarda)` (≥1.96) imprime el valor con `Debug` al fallar.
- Con `!` estable (≥1.100), `Result<T, !>` y `Result<T, Infallible>` se desestructuran con `let Ok(v) = r;`.

## Macros declarativas

- Operan sobre tokens antes de comprobar tipos. Fragmentos: `expr`, `ident`, `ty`, `path`, `pat`, `stmt`, `block`, `item`, `meta`, `vis`, `lifetime`, `literal`, `tt`. Repetición `$( … ) sep? (*|+|?)`; `$(,)?` acepta coma final.
- Úsalas para repetir `impl` por muchos tipos sin trait unificador, sintaxis variádica (`vec!`, `map!`) y tests parametrizados. No sustituyen funciones ni genéricos.
- Higiene parcial: locales y etiquetas de la macro no chocan con las del llamador; ítems (funciones, tipos, módulos, campos) se resuelven en el sitio de la llamada. En macros exportadas: `$crate::ruta` y rutas absolutas (`::std::…`, `::core::cmp::min`).
- `$x:expr` aparece dos veces en la expansión: la expresión del llamador se evalúa dos veces. Enlázala a un `let` dentro de un bloque `{ … }`.
- `#[macro_export]` la pone en la raíz del crate (`$crate` apunta ahí). Sin él es local al módulo y solo se usa tras su definición; entre módulos, `pub(crate) use mi_macro;`.
- Edición 2024: el fragmento `expr` acepta también `const { … }` y `_`; `expr_2021` conserva el comportamiento anterior. Un `macro_rules!` sin especificador de fragmento no compila. Desde 1.94 las macros de `std` entran por el prelude: una `matches!` propia puede ser ambigua (impórtala explícita).
- `cfg_select!` (≥1.95) sustituye al crate `cfg-if`.
- Depurar: `cargo expand` (requiere nightly) o `rustc -Zunpretty=expanded` **[nightly]**; `trace_macros!` **[nightly]**. En estable: un test con valores concretos y `trybuild` para los casos que deben fallar.
- Mantén las macros pequeñas y con doctest. Pasadas ~30 líneas o con sintaxis compleja, piensa en una proc-macro o en no usar macro.

## Macros procedurales

- Viven en un crate aparte con `[lib] proc-macro = true`, que solo exporta macros; patrón habitual `mi-crate` + `mi-crate-macros`, con el segundo reexportado por el primero.
- Tres tipos: derive (`#[derive(Mi)]`, el más limpio y predecible), atributo (`#[mi]`, reescribe el ítem) y función-like (`mi!(…)`, DSL validado al compilar).
- Herramientas: `syn` (AST), `quote` (generar), `proc-macro2` (tokens testeables fuera del compilador), `trybuild` (el caso debe no compilar, con su `.stderr`), `cargo expand`.
- Escalera: función → genérico o trait → `macro_rules!` → proc-macro. Sube solo si el peldaño anterior no puede expresarlo.
- Sí: derive por campo o variante, atributo que reescribe una función, DSL con validación en compilación, boilerplate estructural que los tipos no abstraen.
- No: bastan genéricos, trait con método por defecto o `macro_rules!` corta; objetivo de poco boilerplate; uso único en una aplicación. Cuesta un crate compilado antes, `syn` pesado, peor autocompletado y errores opacos.
- Seguridad: la macro ejecuta código arbitrario en la máquina de quien compila. Audita las nuevas y sus dependencias como código de `build` (`cargo-deny`, `cargo-vet`; ver `rust-security-io`). No leas disco ni red en la expansión.
- Errores: nunca `panic!`/`unwrap` sobre entrada del usuario; devuelve `compile_error!` o `syn::Error::to_compile_error()` con el `Span` del token culpable.
- Sin higiene automática: rutas absolutas (`::std::…`, `::mi_crate::…`) y `Span::call_site`/`mixed_site` a conciencia.
- `trybuild`: un `.rs` por caso en `tests/ui/` con su `.stderr`; un test lanza `trybuild::TestCases::new().compile_fail("tests/ui/*.rs")` (`pass(...)` para los que compilan). La primera vez, `TRYBUILD=overwrite cargo test`: revisa el diff antes de versionar los `.stderr`, que cambian con el compilador (fija el toolchain; ver `rust-versions`).
