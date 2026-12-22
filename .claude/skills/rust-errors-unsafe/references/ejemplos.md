# Ejemplos verificados

Los snippets compilan en edición 2024 con `cargo clippy --all-targets -- -D warnings` y `cargo test` bajo Rust 1.100.1, con `thiserror` 2.0.21, `anyhow` 1.0.105 y `miette` 7.6.0 (verificado en diciembre de 2026; confirma las versiones actuales). El crate de prueba declara `unsafe_op_in_unsafe_fn = "deny"` y los módulos se llaman entre sí (`crate::errors`, `crate::boundary`). Los módulos de prueba de los cuatro primeros snippets se omiten. Miri no se ejecutó.

## Error tipado de librería, `?` y `let … else`

```rust
use std::{fs, io, num::ParseIntError, path::Path};

/// Library error: the caller can `match`.
#[derive(Debug, thiserror::Error)]
#[non_exhaustive]
pub enum LoadError {
    /// I/O failure (keeps the cause with `#[source]`).
    #[error("could not read {path}")]
    Io {
        /// Path involved.
        path: String,
        /// Original cause.
        #[source]
        source: io::Error,
    },
    /// The content is not an integer.
    #[error("invalid content")]
    Parse(#[from] ParseIntError),
}

/// `?` converts `ParseIntError` through `From`; the `io::Error` is wrapped by hand to add the path.
pub fn load_port(path: &Path) -> Result<u16, LoadError> {
    let text = fs::read_to_string(path)
        .map_err(|source| LoadError::Io { path: path.display().to_string(), source })?;
    Ok(text.trim().parse()?)
}

/// `let ... else` for early exits without nesting.
#[must_use]
pub fn first_word(s: &str) -> &str {
    let Some(w) = s.split_whitespace().next() else {
        return "";
    };
    w
}

```

## Aplicación con `anyhow` y `ExitCode`

```rust
use std::{path::Path, process::ExitCode};

use anyhow::{Context, Result};

use crate::errors::load_port;

/// Application layer: `anyhow::Result` plus `.context`; the binary decides how to show it.
pub fn app(path: &Path) -> Result<u16> {
    let port = load_port(path).with_context(|| format!("loading {}", path.display()))?;
    anyhow::ensure!(port >= 1024, "reserved port: {port}");
    Ok(port)
}

/// Body of a CLI `fn main() -> ExitCode`.
pub fn main_exit(path: &Path) -> ExitCode {
    match app(path) {
        Ok(_) => ExitCode::SUCCESS,
        Err(err) => {
            // `{err:#}` prints the cause chain on one line; stderr, never stdout.
            eprintln!("error: {err:#}");
            ExitCode::FAILURE
        }
    }
}

```

## Diagnóstico con `miette`

```rust
use miette::{Diagnostic, NamedSource, SourceSpan};
use thiserror::Error;

/// User error with a code fragment and a label.
#[derive(Debug, Error, Diagnostic)]
#[error("invalid value in the configuration")]
#[diagnostic(code(acme::config::bad_value), help("use a positive integer"))]
pub struct ConfigError {
    #[source_code]
    pub src: NamedSource<String>,
    #[label("here")]
    pub span: SourceSpan,
}

pub fn parse_positive(name: &str, text: &str) -> miette::Result<u32> {
    let value = text.split('=').nth(1).map_or("", str::trim);
    value.parse::<u32>().map_err(|_| {
        let start = text.find('=').map_or(0, |i| i + 1);
        ConfigError {
            src: NamedSource::new(name, text.to_owned()),
            span: (start, text.len() - start).into(),
        }
        .into()
    })
}

```

## Aislar código ajeno con `catch_unwind` y hook global

```rust
use std::panic::{self, AssertUnwindSafe};

/// Isolate third-party work (plugin, hook) and turn a panic into a `Result`.
pub fn isolate<T>(f: impl FnOnce() -> T) -> Result<T, String> {
    panic::catch_unwind(AssertUnwindSafe(f)).map_err(|p| {
        p.downcast_ref::<&str>()
            .map(|s| (*s).to_owned())
            .or_else(|| p.downcast_ref::<String>().cloned())
            .unwrap_or_else(|| "panic without message".into())
    })
}

/// Global hook: log the panic with location and delegate to the previous hook.
pub fn install_hook() {
    let prev = panic::take_hook();
    panic::set_hook(Box::new(move |info| {
        eprintln!("internal bug: {info}");
        prev(info);
    }));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn isolates() {
        assert_eq!(isolate(|| 2 + 2), Ok(4));
        let r: Result<(), _> = isolate(|| panic!("boom"));
        assert_eq!(r, Err("boom".to_owned()));
    }
}
```

## Frontera `unsafe` en edición 2024

Exportaciones C, handle opaco y test.

```rust
//! `unsafe` boundary: all the unsafe code of the workspace lives here.
#![expect(unsafe_code, reason = "audited FFI boundary; see SAFETY on each block")]

use std::{
    ffi::{CStr, c_char},
    panic::{AssertUnwindSafe, catch_unwind},
};

unsafe extern "C" {
    /// Pure and without preconditions: callable without `unsafe`.
    pub safe fn abs(x: i32) -> i32;
    /// Requires a valid pointer to a NUL-terminated string.
    pub unsafe fn strlen(s: *const c_char) -> usize;
}

/// Length in bytes of a C string.
///
/// # Safety
/// `s` must be non-null, point to a NUL-terminated string and stay valid and
/// unmutated during the call.
pub unsafe fn c_len(s: *const c_char) -> usize {
    // SAFETY: the caller upholds the contract of `strlen` (see `# Safety`).
    unsafe { strlen(s) }
}

/// Safe wrapper: the invariant comes from `&CStr` (non-null, trailing NUL).
#[must_use]
pub fn len_of(s: &CStr) -> usize {
    // SAFETY: `CStr::as_ptr` is valid and NUL-terminated while `s` lives.
    unsafe { c_len(s.as_ptr()) }
}

/// Exported with C ABI. In 2024 `no_mangle` goes inside `unsafe(...)`.
/// Returns 0 on success, 1 if `out` is null, 2 if there is no quotient, -1 on panic.
///
/// # Safety
/// `out` must be null or point to a writable, aligned `i32`.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn acme_checked_div(a: i32, b: i32, out: *mut i32) -> i32 {
    // A panic must not cross `extern "C"` (it aborts): catch it and return a code.
    let r = catch_unwind(AssertUnwindSafe(|| {
        if out.is_null() {
            return 1;
        }
        match a.checked_div(b) {
            Some(v) => {
                // SAFETY: `out` is non-null (checked above); the contract requires writable and aligned.
                unsafe { out.write(v) };
                0
            }
            None => 2,
        }
    }));
    r.unwrap_or(-1)
}

/// Opaque C-style handle: `Box::into_raw` / `Box::from_raw`.
pub struct Counter(u64);

/// Creates a counter; the caller must release it with [`acme_counter_free`].
#[unsafe(no_mangle)]
pub extern "C" fn acme_counter_new() -> *mut Counter {
    Box::into_raw(Box::new(Counter(0)))
}

/// Increments and returns the new value.
///
/// # Safety
/// `p` must come from `acme_counter_new`, not be freed and not be used from another thread at once.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn acme_counter_inc(p: *mut Counter) -> u64 {
    // SAFETY: by contract `p` is a live `Counter` with exclusive access.
    let c = unsafe { &mut *p };
    c.0 += 1;
    c.0
}

/// # Safety
/// `p` must come from `acme_counter_new` and not have been freed before.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn acme_counter_free(p: *mut Counter) {
    if !p.is_null() {
        // SAFETY: by contract `p` is a live `Box<Counter>` and the sole owner.
        drop(unsafe { Box::from_raw(p) });
    }
}

#[cfg(test)]
mod tests {
    use std::{ffi::CString, ptr};

    use super::*;

    #[test]
    fn boundary() {
        let c = CString::new("hola").expect("no NUL");
        assert_eq!(len_of(&c), 4);
        assert_eq!(abs(-3), 3);
        let mut out = 0;
        // SAFETY: `out` is a writable, aligned local `i32`.
        unsafe {
            assert_eq!(acme_checked_div(7, 2, &raw mut out), 0);
            assert_eq!(out, 3);
            assert_eq!(acme_checked_div(7, 0, &raw mut out), 2);
            assert_eq!(acme_checked_div(7, 2, ptr::null_mut()), 1);
        }
        let p = acme_counter_new();
        // SAFETY: `p` comes from `acme_counter_new`, is unique and freed once.
        unsafe {
            assert_eq!(acme_counter_inc(p), 1);
            assert_eq!(acme_counter_inc(p), 2);
            acme_counter_free(p);
        }
    }
}
```

## `CString` vivo, provenance estricta y `MaybeUninit`

```rust
use std::ffi::{CString, NulError};
use std::mem::MaybeUninit;

use crate::boundary::c_len;

/// `CString` bound to a variable: it lives for the whole FFI call.
pub fn safe_c_len(input: &str) -> Result<usize, NulError> {
    let cstr = CString::new(input)?; // fails on an interior NUL
    // SAFETY: `cstr` is non-null, NUL-terminated and alive during the call.
    Ok(unsafe { c_len(cstr.as_ptr()) })
}

/// Strict provenance: `map_addr` changes the address and keeps the provenance.
#[must_use]
pub fn align_up(p: *const u8, align: usize) -> *const u8 {
    debug_assert!(align.is_power_of_two());
    p.map_addr(|a| (a + (align - 1)) & !(align - 1))
}

/// `MaybeUninit`: write each slot with `write`, only then assume it initialized.
#[must_use]
pub fn squares() -> [u32; 4] {
    let mut buf = [const { MaybeUninit::<u32>::uninit() }; 4];
    for (slot, n) in buf.iter_mut().zip(0u32..) {
        slot.write(n * n);
    }
    // SAFETY: the loop wrote all 4 slots; both arrays have the same layout.
    unsafe { std::mem::transmute::<[MaybeUninit<u32>; 4], [u32; 4]>(buf) }
}

```

## Contrastes

Todo compila salvo dos casos que rustc rechaza con `-D warnings`: `CString::new(s).unwrap().as_ptr()` (`dangling_pointers_from_temporaries`) y `String` en una firma `extern "C"` (`improper_ctypes_definitions`); el atributo de la primera línea los silencia solo para poder compilar el resto. Con `-W clippy::unwrap_used` y `-W clippy::undocumented_unsafe_blocks` avisan también `port`, `first` y los dos `unwrap` de `bad` y `good`.

```rust
#![allow(dangling_pointers_from_temporaries, improper_ctypes_definitions)]
use std::ffi::{CString, c_char};

use crate::errors::{LoadError, load_port};

// ❌: library panics on external input.
pub fn port(text: &str) -> u16 {
    text.trim().parse().unwrap() // clippy::unwrap_used
}
// ✅
pub fn port_ok(text: &str) -> Result<u16, std::num::ParseIntError> {
    text.trim().parse()
}

// ❌: anyhow in a library API.
pub fn load(path: &str) -> anyhow::Result<u16> {
    Ok(std::fs::read_to_string(path)?.trim().parse()?)
}
// ✅
pub fn load_ok(path: &std::path::Path) -> Result<u16, LoadError> {
    load_port(path)
}

// ❌: wide block, no check, no contract.
pub fn first(v: &[u8]) -> u8 {
    unsafe { *v.as_ptr() }
}
// ✅ Sin unsafe: la alternativa segura rinde igual.
pub fn first_ok(v: &[u8]) -> Option<u8> {
    v.first().copied()
}

#[expect(unsafe_code)]
mod ffi {
    use super::*;
    unsafe extern "C" {
        pub unsafe fn strlen(s: *const c_char) -> usize;
    }
}
use ffi::strlen;

// ❌: temporary CString dropped at the end of the statement.
#[expect(unsafe_code)]
pub fn bad(s: &str) -> usize {
    let p = CString::new(s).unwrap().as_ptr();
    // SAFETY: NOT sound; example of the bug.
    unsafe { strlen(p) }
}
// ✅
#[expect(unsafe_code)]
pub fn good(s: &str) -> usize {
    let c = CString::new(s).unwrap();
    // SAFETY: `c` is non-null, NUL-terminated and alive.
    unsafe { strlen(c.as_ptr()) }
}

// ❌: String across the boundary.
#[unsafe(no_mangle)]
pub extern "C" fn greet(_name: *const std::ffi::c_char) -> String {
    String::new()
}
```

## `unsafe` no salta el borrow checker

```rust
// ❌ E0499: dentro de `unsafe` siguen valiendo las reglas de préstamo.
pub fn bad() {
    let mut x = 0;
    unsafe {
        let a = &mut x;
        let b = &mut x;
        *a += 1;
        *b += 1;
    }
}

// ✅ Se divide el préstamo en vez de callar al compilador.
pub fn swap_ends(v: &mut [u32]) {
    let n = v.len();
    if n < 2 {
        return;
    }
    let (head, tail) = v.split_at_mut(n - 1);
    std::mem::swap(&mut head[0], &mut tail[0]);
}
```
