---
name: rust-interop
description: "PyO3 y maturin con uv, WebAssembly (wasm-bindgen, wasip2), no_std y embebido, cross-compilation (zigbuild, musl, cross). Úsala al exponer Rust a Python, compilar a wasm32, portar a no_std o compilar para otro target. No cubre wheels ni CI (python-native-deploy) ni FFI con C (rust-errors-unsafe)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
  - "**/pyproject.toml"
---

# rust-interop

Interop de Rust con Python (PyO3, maturin), WebAssembly, `no_std`/embebido y compilación cruzada. Edición 2024.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-47 · Bindings PyO3 o módulo WebAssembly.**
  - PyO3: separa un núcleo Rust puro (sin tipos de PyO3, con tests propios) de una capa delgada de bindings (`crate-type = ["cdylib", "rlib"]`) que solo convierte tipos y errores. Basta con módulos distintos en un crate; usa un crate aparte (`pkg-core`) si lo reutilizan CLI, WASM o `no_std`. Así el núcleo se prueba sin enlazar `libpython`.
  - `impl From<TuError> for PyErr` y `PyResult<T>`; nunca `unwrap`/`expect`/`panic` en un `#[pyfunction]`: un panic llega a Python como `PanicException`, que hereda de `BaseException` y `except Exception` no la captura.
  - Cómputo largo o E/S bloqueante dentro de `py.detach(move || …)` (≥0.26; antes `allow_threads`; `Python::attach` reemplaza a `with_gil`). `Bound` nunca entra en el cierre y `Py<T>` sí. Un `&[u8]` solo recibe `bytes` (inmutable) y puede capturarse en `detach` sin copiar; para aceptar también `bytearray`, recibe `Cow<[u8]>` o `PyBackedBytes`.
  - Sin la feature `extension-module` (obsoleta con maturin ≥1.9.4, que fija `PYO3_BUILD_EXTENSION_MODULE`): no la pongas en `Cargo.toml` ni en `[tool.maturin] features`. En Linux no rompe `cargo test` (comprobado); en macOS, según la documentación de PyO3, un módulo de extensión sin `libpython` exige argumentos de linker (`-undefined dynamic_lookup`) (sin verificar).
  - Free-threaded: solo 3.14t y posteriores (3.13t se retiró en PyO3 0.29). El valor por defecto es `gil_used = false` (≥0.28): cada `#[pyclass]` debe ser seguro entre hilos (`frozen`, o estado tras `Mutex`/`RwLock`/atómicos); si no lo es, `#[pyo3::pymodule(gil_used = true)] mod m { … }`.
  - WASM: pocas llamadas gruesas JS↔Wasm con datos en bloque (cada cruce copia); la CLI `wasm-bindgen` con la **misma versión exacta** que el crate (si no, «schema version mismatch»); sin `wasm_js` de `getrandom` en una biblioteca, solo en la aplicación final.
- **R-50 · Biblioteca portable (host, WASM, embebido) o binario estático Linux.**
  - `#![cfg_attr(not(feature = "std"), no_std)]` con features aditivas `default = ["std"]`, `std = ["alloc"]`, `alloc = []`; `core` separado de `alloc`. En CI, `cargo check --no-default-features` sobre un target sin `std` (`wasm32v1-none` o `thumbv7em-none-eabihf`; `wasm32-unknown-unknown` trae `std` y no detecta la fuga).
  - Binarios estáticos con `*-unknown-linux-musl` o `cargo-zigbuild`; nunca `cross` de crates.io (desactualizado: desde git o no se usa; ver `references/nostd-cross.md`).
  - Motivo: un crate «no_std» que arrastra `std` por un `default-features` heredado no compila en el target. Mínimo ≥1.93 (musl 1.2.5).

## Decidir

| Objetivo | Por defecto | Alternativa |
|---|---|---|
| Acelerar un núcleo caliente de Python | PyO3 + maturin + uv | `cffi`/`ctypes` sobre C ABI; Cython |
| Un wheel para varias versiones | `abi3-py3XX` | wheel por versión (necesario para free-threaded) |
| Python 3.15 con y sin GIL | `abi3t` (PEP 803) + wheel por versión para 3.14t | solo abi3: no carga en free-threaded |
| Publicar en PyPI | maturin-action + trusted publishing (`uv publish`); detalle en `python-native-deploy` | `twine` con token |
| Rust en navegador/Node | `wasm-pack build --target bundler\|web` | `wasm-bindgen` CLI + `wasm-opt` |
| Plugin aislado o serverless | `wasm32-wasip2` + `wasmtime` + WIT | `wasm32-wasip1` |
| Biblioteca en host, wasm y MCU | `no_std` + `alloc` por feature | solo `std` |
| Firmware con concurrencia | `embassy` (async) | RTIC; bare-metal `cortex-m-rt` |
| Colección sin heap | `heapless` (`push` devuelve `Err`) | `arrayvec`, `alloc::Vec` |
| Cross a Linux/macOS desde cualquier host | `cargo-zigbuild` | `cross` (git), linker nativo, runner nativo |
| Binario Linux estático | `*-linux-musl` | glibc dinámico |

Rust en Python no se justifica para lógica fina ni para E/S que `asyncio` ya resuelve: la frontera (conversión de tipos, GIL) anula la ganancia.

## Gotchas

- `lib.name`, `#[pymodule] mod` y el último segmento de `module-name` coinciden (`_core` / `pkg._core`). Si no: `ImportError: dynamic module does not define module export function`.
- uv no ve cambios en `.rs`: declara `[tool.uv] cache-keys` (`pyproject.toml`, `Cargo.toml`, `Cargo.lock`, `src/**/*.rs`) o ejecuta `uv sync --reinstall-package pkg`. `maturin develop` compila en debug: mide con `--release`.
- `panic = "abort"` en un wheel mata el intérprete. En `[tool.maturin]` indica siempre `python-source` (layout mixto) y `module-name`.
- Datos grandes: `&[u8]` (copia cero desde `bytes`), `PyBytes::new_with`, crate `numpy`, protocolo de buffer. `String`/`Vec<u8>` por valor copian. `async fn` en `#[pyfunction]` es `[experimental]`; para async real, `pyo3-async-runtimes`.
- `getrandom` no soporta `wasm32-unknown-unknown` por defecto (compile_error): `wasm_js` solo en el binario final. WASI no necesita nada.
- En `wasm32-unknown-unknown` no hay hilos ni reloj: `Instant::now()` y `thread::spawn` fallan; usa `web_time`/`performance.now()` y Web Workers (sin verificar caso por caso). Sin `tokio` multihilo, `time` ni `net`.
- Un struct `#[wasm_bindgen]` cruza por handle: el lado JS llama `.free()`. El bloque de imports de JS es `unsafe extern "C"` en edición 2024.
- `wasm32-wasi` ya no existe: es `wasm32-wasip1`. `wasm32v1-none` es solo `core`/`alloc`, sin imports.
- `no_std` falsamente portable: una dependencia con defaults activa `std` en silencio. `cargo tree -e features` lo muestra; `cargo hack check --feature-powerset` comprueba las combinaciones.
- `HashMap` no existe sin `std`: `hashbrown`, `heapless::FnvIndexMap` o `BTreeMap` con `alloc`. `anyhow` no va en firmware; `thiserror` v2 sí con `std` desactivado. `core::error::Error` es ≥1.81.
- Edición 2024: referenciar un `static mut` es error (`static_mut_refs`). Usa `critical_section::Mutex<RefCell<…>>`, atómicos o `StaticCell`. `-Zbuild-std` **[nightly]** solo para targets Tier 3.
- `build.rs` mide el host con `cfg!(target_os)`; el destino está en `CARGO_CFG_TARGET_OS` (comprobado: bajo `--target wasm32-unknown-unknown` el primero dice linux).
- Cross a macOS o Windows MSVC desde Linux tiene límites de SDK y licencia: runners nativos en CI. Con `-sys` crates, `rustls` en vez de `openssl`.
- Sin verificar: ejecución real de wasm-pack, wasmtime, embassy, cargo-zigbuild y los workflows de Actions.

## Checklist

- **CR-PY-01** · CRITICAL · revisión · falla si un `#[pyfunction]` contiene `unwrap`, `expect` o `panic`.
- **CR-PY-02** · WARNING · revisión · falla si un cómputo largo retiene el GIL (sin `py.detach`).
- **CR-PY-03** · WARNING · `grep -rn extension-module Cargo.toml pyproject.toml`; `uv run maturin develop --uv` y `python -c "import pkg"` · falla si aparece `extension-module`, o si `lib.name`, `module-name` y `#[pymodule]` no coinciden (el import da `ImportError: dynamic module does not define module export function`; `maturin build` solo no lo detecta).
- **CR-PY-04** · WARNING · revisión: `grep -n cache-keys pyproject.toml`, `grep -rn -e '--locked' .github` y el paso de publicación · falla sin `tool.uv.cache-keys` (`.rs`, `Cargo.toml`, `Cargo.lock`), sin `--locked`, o con publicación por token de larga vida.
- **CR-WASM-01** · WARNING · `wasm-bindgen --version` · falla si `wasm_js` de `getrandom` está activo en una biblioteca, o si la CLI difiere en versión del crate.
- **CR-WASM-02** · SUGGESTION · `wasm-opt`, `twiggy` · falla con muchas llamadas finas JS↔Wasm o sin `opt-level = "s"`, `lto` y `wasm-opt`.
- **CR-NOSTD-01** · CRITICAL · `cargo check --no-default-features --target wasm32v1-none` (o `thumbv7em-none-eabihf`); `cargo tree -e features` · falla si un crate `no_std` depende de `std` por un `default-features` heredado. No uses `wasm32-unknown-unknown`: trae `std` y no lo detecta (comprobado).
- **CR-NOSTD-02** · WARNING · `cargo hack check --feature-powerset --no-default-features --target wasm32v1-none` · falla si las features no son aditivas (`std` debe activar `alloc`) o no hay esa comprobación en CI.
- **CR-XC-01** · WARNING · revisión, `build.rs` · falla con `cross` de crates.io, `openssl` donde cabía `rustls`, o `cfg!(target_os)` en `build.rs` en vez de `CARGO_CFG_TARGET_*`.
- **CR-UNS-06** · CRITICAL · revisión · falla con referencias a `static mut` en firmware o con `unsafe` sin `// SAFETY:`.

## Referencias

- [references/pyo3-maturin.md](references/pyo3-maturin.md): abrir al crear o depurar un paquete PyO3 (layout, `Cargo.toml`, `pyproject.toml`, abi3/free-threaded, versiones; wheels y CI remiten a `python-native-deploy`).
- [references/wasm.md](references/wasm.md): abrir para `wasm-bindgen`, `wasm-pack`, tests de navegador, tamaño, `getrandom`, WASI y componentes WIT.
- [references/nostd-cross.md](references/nostd-cross.md): abrir para bibliotecas `no_std`, `heapless`, `embedded-hal`, Embassy, targets embebidos y cross-compilation.
- [references/ejemplos.md](references/ejemplos.md): código verificado y contrastes ❌/✅ (frontera PyO3, `no_std`, dependencias portables).

## Skills hermanas

- `rust-errors-unsafe`: FFI con C (`bindgen`, `cbindgen`), reglas de `unsafe` y errores con `thiserror`.
- `rust-project`: features, workspaces, semver y publicación de crates.
- `rust-async`: `tokio`, `select!` y cancelación (el equivalente en Embassy se resume aquí).
- `python-native-deploy`: wheels, CI, empaquetado y contenedores del lado Python.
- `rust-testing`: nextest, `cargo hack`, Miri y workflows de CI.
