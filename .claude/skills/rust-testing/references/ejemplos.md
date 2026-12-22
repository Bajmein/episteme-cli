# Ejemplos verificados

Todos compilados con `cargo clippy --all-targets -- -D warnings` y ejecutados con `cargo test` en Rust 1.100.1, edición 2024 (crate de prueba `t9`, con los lints y el `clippy.toml` de [lints-ci.md](lints-ci.md)), salvo lo que se indica como no ejecutado. Paquetes: `divan` 0.1.21, `insta` 1.49.0, `proptest` 1.12.0, `assert_cmd` 2.2.2, `predicates` 3.1.4, `trybuild` 1.0.128, `libfuzzer-sys` 0.4.13 (verificado en diciembre de 2026; confirma las versiones actuales).

## Sujeto de pruebas con unitarios, snapshot y propiedades

```rust
// src/lib.rs
//! Parser de pares `clave=valor` usado como sujeto de pruebas.

use std::collections::BTreeMap;
use std::fmt::Write as _;

pub mod expect_demo;

/// Error de parseo con la línea (1-based) que falló.
#[derive(Debug, PartialEq, Eq)]
pub enum ParseError {
    /// La línea no contiene `=`.
    MissingEquals {
        /// Número de línea (1-based).
        line: usize,
    },
    /// La clave está vacía.
    EmptyKey {
        /// Número de línea (1-based).
        line: usize,
    },
}

/// Parsea un texto `clave=valor` por línea; ignora líneas vacías y `#`.
///
/// # Errors
/// Devuelve [`ParseError`] con la línea que no cumple el formato.
///
/// # Examples
/// ```
/// let m = t9::parse("a=1\n# nota\nb = 2").unwrap();
/// assert_eq!(m["b"], "2");
/// ```
pub fn parse(input: &str) -> Result<BTreeMap<String, String>, ParseError> {
    let mut out = BTreeMap::new();
    for (i, raw) in input.lines().enumerate() {
        let line = raw.trim();
        if line.is_empty() || line.starts_with('#') {
            continue;
        }
        let n = i + 1;
        let (k, v) = line.split_once('=').ok_or(ParseError::MissingEquals { line: n })?;
        let k = k.trim();
        if k.is_empty() {
            return Err(ParseError::EmptyKey { line: n });
        }
        out.insert(k.to_owned(), v.trim().to_owned());
    }
    Ok(out)
}

/// Serializa en el mismo formato (orden determinista por `BTreeMap`).
#[must_use]
pub fn render(map: &BTreeMap<String, String>) -> String {
    map.iter().fold(String::new(), |mut acc, (k, v)| {
        let _ = writeln!(acc, "{k}={v}");
        acc
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use proptest::prelude::*;

    #[test]
    fn rechaza_linea_sin_igual() {
        assert_eq!(parse("a=1\nbasura"), Err(ParseError::MissingEquals { line: 2 }));
    }

    #[test]
    fn snapshot_de_errores() {
        insta::assert_debug_snapshot!(parse("=x"), @"
        Err(
            EmptyKey {
                line: 1,
            },
        )
        ");
    }

    proptest! {
        #[test]
        fn roundtrip(m in prop::collection::btree_map("[a-z][a-z0-9_]{0,8}", "[a-z0-9]{0,8}", 0..8)) {
            prop_assert_eq!(parse(&render(&m)).unwrap(), m);
        }

        #[test]
        fn parse_total(s in "\\PC{0,64}") {
            let _ = parse(&s);
        }
    }
}
```

## Integración y `assert_matches!`

```rust
// tests/cli_like.rs: solo ve la API pública; el `//!` hace falta por `missing_docs = "warn"`
//! Test de integración: solo ve la API pública.
#[test]
fn render_es_estable() {
    let m = t9::parse("b=2\na=1").unwrap();
    assert_eq!(t9::render(&m), "a=1\nb=2\n");
}
```

```rust
// tests/assert_matches.rs: std::assert_matches! (≥1.96) está en la raíz de std; exige toolchain ≥1.96
//! Patrones con `assert_matches!`.
#[test]
fn patron() {
    std::assert_matches!(Some(1), Some(n) if n > 0);
}
```

## Binario con `assert_cmd` y casos de no compilación con `trybuild`

```rust
// tests/cli.rs: [dev-dependencies] assert_cmd, predicates; "saluda" es el nombre del [[bin]]
//! CLI con `assert_cmd`.
use assert_cmd::Command;
use predicates::prelude::*;

#[test]
fn sin_argumentos_falla_con_codigo_2() {
    Command::cargo_bin("saluda")
        .unwrap()
        .assert()
        .code(2)
        .stderr(predicate::str::contains("falta"));
}
```

```rust
// tests/ui.rs, con tests/ui/no_compila.rs dentro (`let x: u32 = "no";`).
// Primera vez: `TRYBUILD=overwrite cargo test --test ui` crea tests/ui/no_compila.stderr; revisa su diff.
//! trybuild.
#[test]
fn ui() {
    let t = trybuild::TestCases::new();
    t.compile_fail("tests/ui/*.rs");
}
```

## Benchmark con divan

```toml
# Cargo.toml
[[bench]]
name = "parse"
harness = false
```

```rust
// benches/parse.rs: `cargo bench` (ejecutado)
//! Benchmark con divan: `cargo bench`.
use std::fmt::Write as _;
use std::hint::black_box;

use divan::Bencher;

fn main() {
    divan::main();
}

fn entrada(n: usize) -> String {
    let mut s = String::new();
    for i in 0..n {
        let _ = writeln!(s, "k{i}=v{i}");
    }
    s
}

#[divan::bench(args = [10, 1_000])]
fn parse_n(bencher: Bencher, n: usize) {
    bencher
        .with_inputs(|| entrada(n))
        .bench_refs(|s| black_box(t9::parse(s)));
}
```

## Target de cargo-fuzz

Compilado y pasado por clippy como binario (fuera del workspace, con `libfuzzer-sys`); **no ejecutado**: `cargo +nightly fuzz run` exige nightly y la herramienta no está instalada.

```rust
// fuzz/fuzz_targets/parse_roundtrip.rs
#![no_main]

use libfuzzer_sys::fuzz_target;

fuzz_target!(|data: &[u8]| {
    let Ok(text) = std::str::from_utf8(data) else {
        return;
    };
    if let Ok(map) = t9::parse(text) {
        let again = t9::parse(&t9::render(&map));
        assert_eq!(again, Ok(map));
    }
});
```

## `#[expect]` con motivo

```rust
// src/expect_demo.rs: se declara en lib.rs con `pub mod expect_demo;`
//! `#[expect]` (≥1.81): suprime un lint y falla si deja de dispararse.

/// Convierte un índice de 64 bits a `u32` truncando (decisión documentada).
#[must_use]
#[expect(
    clippy::cast_possible_truncation,
    reason = "los índices del formato caben en u32 por contrato (ver la spec)"
)]
pub fn indice(i: u64) -> u32 {
    i as u32
}

/// Lo que `disallowed-types` rechaza se silencia solo aquí, con razón.
#[must_use]
#[expect(clippy::disallowed_types, reason = "estructura interna, nunca se serializa")]
pub fn max_repeticiones(xs: &[u8]) -> usize {
    let mut m: std::collections::HashMap<u8, usize> = std::collections::HashMap::new();
    for x in xs {
        *m.entry(*x).or_default() += 1;
    }
    m.into_values().max().unwrap_or(0)
}
```

## Contrastes

### Test hermético

```rust
// ❌ Depende del entorno: falla con `No such file or directory` (verificado) y usa unwrap sin contexto
#[test]
fn test1() {
    let cfg = std::fs::read_to_string("/tmp/cfg-que-no-existe.txt").unwrap();
    assert!(!cfg.is_empty());
}
```

```rust
// ✅ Hermético: directorio temporal propio, Result y `?` (dev-dependency: tempfile); pasa (verificado)
use std::fs;

#[test]
fn lee_config() -> Result<(), std::io::Error> {
    let dir = tempfile::tempdir()?;
    let ruta = dir.path().join("cfg.txt");
    fs::write(&ruta, "a=1\n")?;
    assert_eq!(fs::read_to_string(&ruta)?, "a=1\n");
    Ok(())
}
```

### `allow` frente a `expect`

```rust
// ❌ Sin motivo: con `allow_attributes_without_reason = "warn"` clippy avisa
//    («`allow` attribute without specifying a reason», verificado) y la supresión
//    sobrevive aunque el código cambie
#[allow(clippy::cast_possible_truncation)]
pub fn idx(i: u64) -> u32 {
    i as u32
}
```

```rust
// ✅ Con motivo; si el lint deja de dispararse, compilar con -D warnings falla
//    («this lint expectation is unfulfilled», verificado con un cuerpo sin `as`)
#[expect(clippy::cast_possible_truncation, reason = "los índices caben en u32 por contrato")]
pub fn idx2(i: u64) -> u32 {
    i as u32
}
```

### Avisos como error en CI

```sh
# ❌ Cambia las banderas de compilación: invalida la caché de dependencias
RUSTFLAGS="-D warnings" cargo build

# ✅ En la línea de comandos de clippy, con toolchain fijado
cargo clippy --workspace --all-targets --all-features --locked -- -D warnings

# ✅ ≥1.97: todos los avisos de compilación como error, sin tocar RUSTFLAGS
CARGO_BUILD_WARNINGS=deny cargo build
# error: warnings are denied by `build.warnings` configuration   (verificado ante una variable sin usar)
```

### Opciones inestables de rustfmt

```toml
# ❌ rustfmt.toml: en estable no falla, solo avisa y el formato diverge entre personas
imports_granularity = "Crate"   # Warning: can't set `imports_granularity = Crate`, unstable features are only available in nightly channel.
```
