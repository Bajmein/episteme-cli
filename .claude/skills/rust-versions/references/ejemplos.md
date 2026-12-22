# Ejemplos

Verificados en diciembre de 2026 con Rust 1.100.1, edición 2024: `cargo clippy --all-targets -- -D warnings` y `cargo test` en verde (los ❌ fallan por el motivo indicado). Confirma tu toolchain antes de copiar.

## Novedades de 1.85 a 1.100 en un archivo

Let chains (≥1.88), `if let` guards (≥1.95), `fmt::from_fn` (≥1.93), `Cell::update` (≥1.88), `DropGuard` y `!` (≥1.100), `cfg_select!` (≥1.95), rangos `Copy` (≥1.96), `array_windows` (≥1.94), `bit_width` (≥1.97), `assert_matches!` (≥1.96).

```rust
use core::mem::DropGuard;
use core::range::Range as CopyRange;
use std::cell::Cell;
use std::collections::HashMap;
use std::fmt;
use std::sync::LazyLock;

static CONFIG: LazyLock<HashMap<&'static str, u16>> =
    LazyLock::new(|| HashMap::from([("http", 8080), ("metrics", 9090)]));

pub fn puerto(nombre: &str, alt: Option<u16>) -> u16 {
    if let Some(p) = CONFIG.get(nombre)
        && *p > 1024
        && alt.is_none()
    {
        return *p;
    }
    match alt {
        Some(p) if let Some(base) = CONFIG.get("http") && p > *base => p,
        Some(_) => 80,
        None => 0,
    }
}

pub fn lista(xs: &[u32]) -> impl fmt::Display + '_ {
    fmt::from_fn(move |f| {
        for (i, x) in xs.iter().enumerate() {
            if i > 0 {
                f.write_str(", ")?;
            }
            write!(f, "{x}")?;
        }
        Ok(())
    })
}

pub fn contar(c: &Cell<u32>) -> u32 {
    c.update(|n| n + 1);
    c.get()
}

pub fn transaccion(log: &mut Vec<String>, falla: bool) -> Result<(), &'static str> {
    let mut guard = DropGuard::new(&mut *log, |l| l.push("rollback".into()));
    guard.push("paso 1".into());
    if falla {
        return Err("falló");
    }
    DropGuard::dismiss(guard).push("commit".into());
    Ok(())
}

pub fn siempre_ok(r: Result<u8, !>) -> u8 {
    match r {
        Ok(v) => v,
    }
}

pub const OS: &str = cfg_select! {
    target_os = "linux" => "linux",
    _ => "other",
};

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct ByteSpan {
    pub bounds: CopyRange<usize>,
}

impl ByteSpan {
    pub const fn new(start: usize, end: usize) -> Self {
        Self { bounds: CopyRange { start, end } }
    }
    pub const fn len(self) -> usize {
        self.bounds.end.saturating_sub(self.bounds.start)
    }
    pub const fn is_empty(self) -> bool {
        self.len() == 0
    }
}

pub fn max_pair_bit_width(samples: &[u32], fallback: Option<u32>) -> u32 {
    let peak = samples.array_windows().map(|&[a, b]| a.saturating_add(b)).max();
    match peak {
        Some(v) if v > 0 => v.bit_width(),
        _ if let Some(fb) = fallback => fb.bit_width(),
        _ => 0,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::assert_matches;

    #[test]
    fn todo() {
        assert_eq!(puerto("metrics", None), 9090);
        assert_eq!(puerto("http", Some(9000)), 9000);
        assert_eq!(lista(&[1, 2]).to_string(), "1, 2");
        assert_eq!(contar(&Cell::new(1)), 2);
        let mut log = vec![];
        assert!(transaccion(&mut log, true).is_err());
        assert_eq!(log, ["paso 1", "rollback"]);
        assert_eq!(siempre_ok(Ok(3)), 3);
        assert_eq!(OS, "linux");
        let s = ByteSpan::new(4, 12);
        assert_eq!(s.len(), 8);
        assert!(!s.is_empty());
        assert_matches!(max_pair_bit_width(&[1, 3, 5, 10], None), 4);
        assert_matches!(max_pair_bit_width(&[], Some(255)), 8);
    }
}
```

## Contraste: constantes y condicionales

```rust
// ❌ clippy y rustc fallan: `std::u32::MAX` obsoleto (≥1.99, `deprecated`),
// `legacy_numeric_constants` y `collapsible_if`.
use std::collections::HashMap;

pub fn viejo(m: &HashMap<String, u32>, clave: &str) -> u32 {
    let limite = std::u32::MAX;
    if let Some(v) = m.get(clave) {
        if *v < limite {
            return *v;
        }
    }
    0
}
```

```rust
// ✅ Edición 2024, ≥1.88: constante asociada y let chain.
use std::collections::HashMap;

pub fn nuevo(m: &HashMap<String, u32>, clave: &str) -> u32 {
    if let Some(v) = m.get(clave)
        && *v < u32::MAX
    {
        return *v;
    }
    0
}

pub fn sum_pairs_good(xs: &[u32]) -> u32 {
    xs.array_windows().map(|&[a, b]| a.saturating_add(b)).sum()
}

/// # Safety
/// `ptr` must be non-null, aligned and point to an initialized `u32`.
pub unsafe fn read_first_good(ptr: *const u32) -> u32 {
    // SAFETY: the caller guarantees validity.
    unsafe { *ptr }
}
```

## Contraste: `unsafe fn` sin bloque

```rust
// ❌ En 2024, E0133 con `unsafe_op_in_unsafe_fn = "deny"` (warn por defecto);
// además clippy pide la sección `# Safety` en la documentación.
pub unsafe fn read_first_bad(ptr: *const u32) -> u32 {
    *ptr
}
```

El ✅ es `read_first_good` del bloque anterior: documenta `# Safety` y delimita la operación con `unsafe { }` y un comentario `SAFETY`.

## Contraste: edición y toolchain

```toml
# ❌ Sin `edition` Cargo asume 2015 (`cargo metadata` da "2015"; let chains falla con
# "let chains are only allowed in Rust 2024 or later"); el canal flotante no reproduce builds.
[package]
name = "x"

# rust-toolchain.toml
[toolchain]
channel = "nightly"
```

```toml
# ✅ Edición 2024, MSRV declarado y toolchain fijado.
[package]
name = "x"
edition = "2024"
rust-version = "1.88"

# rust-toolchain.toml
[toolchain]
channel = "1.100.1"
```

## `Cargo.toml` de una aplicación

```toml
[package]
name = "mi-servicio"
version = "0.1.0"
edition = "2024"            # resolver 3 implícito en paquetes sueltos
rust-version = "1.100"      # aplicación: MSRV = la estable usada
description = "Servicio de ejemplo"
license = "MIT OR Apache-2.0"

[lints.rust]
unsafe_op_in_unsafe_fn = "deny"
rust_2018_idioms = { level = "warn", priority = -1 }

[lints.clippy]
all = { level = "warn", priority = -1 }

[lints.cargo]               # ≥1.100
unused_dependencies = "warn"

[profile.release]
lto = "thin"
codegen-units = 1
```

En una librería, `rust-version` sigue la política de MSRV (por defecto `"1.85"`).

## `.cargo/config.toml`

Verificado con `cargo check` y `cargo update` en 1.100.1.

```toml
[build]
# warnings = "deny"          # ≥1.97: solo en CI (`CARGO_BUILD_WARNINGS=deny`)

[resolver]
incompatible-rust-versions = "fallback"   # ≥1.84; ya es el comportamiento con resolver 3
incompatible-publish-age = "deny"         # ≥1.100; ya es el valor por defecto

[registry]
global-min-publish-age = "7 days"         # ≥1.100: cooldown de dependencias
```

## `rust-toolchain.toml`

```toml
[toolchain]
channel = "1.100.1"                      # exacto en aplicaciones; "stable" en librerías
profile = "minimal"
components = ["rustfmt", "clippy", "rust-src", "rust-analyzer"]
targets = []                             # p. ej. ["wasm32-unknown-unknown"]
```

`rustfmt.toml`: `style_edition = "2024"` (el `edition` del parser lo toma `cargo fmt` de `Cargo.toml`; fijarlo aquí pisa workspaces mixtos).

## Comprobar el MSRV

Con `rust-version = "1.88"` y código de 1.100, `cargo clippy` avisa `current MSRV is 1.88.0 but this item is stable since 1.100.0` (`DropGuard`) y 1.93 (`fmt::from_fn`); solo el job `cargo +1.88 check --locked` lo prueba de verdad.
