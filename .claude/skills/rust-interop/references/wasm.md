# WebAssembly: wasm-bindgen, wasm-pack y WASI

Verificado en diciembre de 2026: `wasm-bindgen` 0.2.130, `wasm-bindgen-test` 0.3.80, `wasm-pack` 0.15.2, `getrandom` 0.4.4, `wasmtime` 51.0.2, `wit-bindgen` 0.64.1. Confirma las versiones actuales. El código de abajo compila con `cargo clippy --target wasm32-unknown-unknown --all-targets -- -D warnings` y `cargo test` en el host; wasm-pack, wasm-bindgen-cli y wasmtime no se ejecutaron.

## Targets

- `wasm32-unknown-unknown`: navegador/JS, con `std` pero sin sistema operativo.
- `wasm32-wasip1` y `wasm32-wasip2`: WASI con `std` (`wasm32-wasi` desapareció: es `wasip1`).
- `wasm32v1-none`: solo `core`/`alloc`, WebAssembly 1.0 sin imports; ideal para `no_std`.
- `wasm32-unknown-emscripten`.

## wasm-bindgen

Cruzan por valor: números, `bool`, `&str`/`String` (copiados, UTF-8 a UTF-16), `Option<T>`, `Vec<primitivo>` (`Box<[T]>`), `JsValue`. Los structs exportados cruzan por handle (JS llama `.free()` o usa `using`). `Result<T, JsError>` lanza `Error` en JS. `web-sys` y `js-sys` se habilitan por feature. `wasm-bindgen-futures` convierte `Promise` y `Future`; no hay hilos ni `tokio` completo. Agrupa en llamadas gruesas: cada cruce JS↔Wasm cuesta.

Cargo.toml: `crate-type = ["cdylib", "rlib"]`, `wasm-bindgen = "0.2.130"`, dev `wasm-bindgen-test = "0.3.80"`.

```rust
use wasm_bindgen::prelude::*;

/// Función exportada: tipos simples cruzan la frontera por valor.
#[wasm_bindgen]
#[must_use]
pub fn palabras(texto: &str) -> usize {
    texto.split_whitespace().count()
}

/// Los errores se convierten en excepciones de JS (`Result<_, JsError>`).
///
/// # Errors
/// Lanza `Error` en JS si `n` es cero.
#[wasm_bindgen]
pub fn dividir(total: u32, n: u32) -> Result<u32, JsError> {
    total.checked_div(n).ok_or_else(|| JsError::new("n no puede ser 0"))
}

/// Clase exportada: JS recibe un objeto con handle; hay que llamar `.free()`.
#[wasm_bindgen]
pub struct Acumulador {
    suma: f64,
}

#[wasm_bindgen]
impl Acumulador {
    #[wasm_bindgen(constructor)]
    #[must_use]
    pub fn new() -> Self {
        Self { suma: 0.0 }
    }

    pub fn sumar(&mut self, x: f64) {
        self.suma += x;
    }

    #[wasm_bindgen(getter)]
    #[must_use]
    pub fn total(&self) -> f64 {
        self.suma
    }
}

impl Default for Acumulador {
    fn default() -> Self {
        Self::new()
    }
}

/// Importar una API del host (aquí `console.log`); en edición 2024 el bloque extern es `unsafe`.
#[wasm_bindgen]
unsafe extern "C" {
    #[wasm_bindgen(js_namespace = console)]
    fn log(s: &str);
}

/// Ejemplo de uso del import.
#[wasm_bindgen]
pub fn saludar(nombre: &str) {
    log(&format!("hola, {nombre}"));
}

#[cfg(test)]
mod tests {
    use super::*;
    use wasm_bindgen_test::wasm_bindgen_test;

    // Se ejecuta con: wasm-pack test --headless --chrome   (NO ejecutado aquí)
    #[wasm_bindgen_test]
    fn cuenta_palabras() {
        assert_eq!(palabras("a b  c"), 3);
    }

    // Lógica pura: corre en el host con cargo test / nextest.
    #[test]
    fn acumula_en_host() {
        let mut a = Acumulador::new();
        a.sumar(1.5);
        assert!((a.total() - 1.5).abs() < f64::EPSILON);
    }
}
```

## Herramientas y flujo

La CLI `wasm-bindgen` (de `wasm-bindgen-cli`) debe tener **exactamente** la versión del crate `wasm-bindgen`; fíjalas en `Cargo.lock` y en CI. Flujo de bajo nivel:

```sh
cargo build --target wasm32-unknown-unknown --release
wasm-bindgen --target web --out-dir pkg target/wasm32-unknown-unknown/release/x.wasm
wasm-opt -Oz pkg/x_bg.wasm -o pkg/x_bg.wasm   # binaryen
```

`wasm-pack` empaqueta ese flujo (build, wasm-bindgen, `package.json`, `wasm-opt`) y corre tests en navegador. Por defecto, `wasm-pack build --release --target bundler|web` para publicar en npm; la CLI directa si ya hay un bundler propio. Valores de `--target`: `bundler`, `web`, `nodejs`, `no-modules`, `deno`. Su repositorio vive ahora en `github.com/wasm-bindgen/wasm-pack`, tras el cierre de la organización `rustwasm` (2025).

Tests: `#[wasm_bindgen_test]` más `wasm-pack test --headless --chrome|--firefox`, o el runner `wasm-bindgen-test-runner` en `.cargo/config.toml` (`[target.wasm32-unknown-unknown] runner = "wasm-bindgen-test-runner"`). La lógica pura se prueba en el host con `cargo test`/nextest: separa núcleo y pegamento como en PyO3.

## Tamaño y rendimiento

```toml
[profile.release]
opt-level = "s"   # o "z"
lto = true
codegen-units = 1
panic = "abort"
```

Evita `format!`/`std::fmt` en rutas calientes. No uses `wee_alloc` (sin mantenimiento; estado actual sin verificar): el allocator por defecto basta. Para analizar tamaño, `cargo bloat` o `twiggy` (estado tras el cierre de rustwasm sin verificar).

## getrandom

`getrandom` no soporta `wasm32-unknown-unknown` por defecto. Comprobado: sin la feature, `cargo check --target wasm32-unknown-unknown` falla con `compile_error!` («you may need to enable the "wasm_js" crate feature»); con `features = ["wasm_js"]` compila (usa `Crypto.getRandomValues`). Actívala solo en la aplicación final o en tests, nunca en una biblioteca. WASI no necesita configuración. Es el error más frecuente al portar crates a wasm.

## WASI y componentes

`wasm32-wasip2` (Tier 2, WASI 0.2) produce componentes (WIT, Component Model) ejecutables en `wasmtime` (Cranelift; límites de fuel y epochs para interrupción cooperativa) o `wasmer`. `wit-bindgen` genera los traits Rust que implementa el componente; `cargo-component` y `wac` construyen y componen. Casos: plugins aislados, serverless, ejecución determinista. Sin sockets generales ni hilos en wasip1; en wasip2 `std::thread` sigue limitado (sin verificar el estado exacto).

```sh
cargo build --target wasm32-wasip2 && wasmtime run target/wasm32-wasip2/debug/app.wasm   # permisos explícitos con --dir
```

```wit
// wit/frames.wit (sintaxis sin verificar con wit-bindgen ni wasmtime)
package acme:frames@0.1.0;

interface codec {
    xor-checksum: func(payload: list<u8>) -> u8;
}

world frame-processor {
    export codec;
}
```
