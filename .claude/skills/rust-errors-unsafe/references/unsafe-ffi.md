# `unsafe` y FFI con C en Rust

Versiones verificadas en diciembre de 2026: confirma la actual en crates.io antes de fijarla.

## Qué autoriza `unsafe`

`unsafe` no apaga el borrow checker: autoriza cinco acciones (desreferenciar punteros crudos, llamar a `unsafe fn` incluidas las de FFI, acceder a `static mut`, implementar un `unsafe trait` como `Send`, `Sync` o `GlobalAlloc`, y leer campos de `union`) a cambio de que tú garantices las invariantes.

El objetivo es minimizar y encapsular: un `unsafe` pequeño, dentro de un módulo con una API segura cuyos tipos hagan imposible violar el contrato (`len_of(&CStr)` en [ejemplos.md](ejemplos.md)). Ningún código seguro externo debe poder provocar UB con ninguna combinación de argumentos. Una función segura que sí puede es unsound: si una API no es segura de usar, márcala `unsafe`.

- `// SAFETY:` sobre cada bloque; `# Safety` en la doc de cada `unsafe fn` o `unsafe trait`.
- Lints: `clippy::undocumented_unsafe_blocks`, `missing_safety_doc` y `multiple_unsafe_ops_per_block` (un bloque, una operación).
- Perímetro: todo el `unsafe` en un crate pequeño (`acme-sys`) con `#![expect(unsafe_code, reason = "…")]` (`#[expect]` ≥1.81) y `unsafe_code = "forbid"` en el resto del workspace. El crate aislado no debe heredar `[lints] workspace = true` mientras el workspace tenga `forbid` (E0453); con `deny` en el workspace, el `expect` sí funciona.

## Edición 2024

Comprobado compilando con rustc 1.100.1:

- `unsafe_op_in_unsafe_fn` es warn por defecto (no error): el cuerpo de una `unsafe fn` deja de ser implícitamente un bloque `unsafe` (E0133). Hace falta un `unsafe {}` explícito con su `// SAFETY:`. Súbelo a `deny` en el crate unsafe.
- Los bloques extern son `unsafe extern "C" { … }` (≥1.82), y sin `unsafe` da el error `extern blocks must be unsafe`. Cada ítem es `safe fn` (sin precondiciones de memoria para el llamador) o `unsafe fn`.
- `no_mangle`, `export_name` y `link_section` van como `#[unsafe(no_mangle)]`; el atributo desnudo da `unsafe attribute used without unsafe` (lint de migración `unsafe_attr_outside_unsafe`). Una colisión de símbolos puede corromper el enlazado.
- `static_mut_refs` es deny: ninguna referencia a un `static mut`. Alternativas en orden: atómicos, `Mutex`/`RwLock`, `LazyLock`/`OnceLock`; si debes pasar un puntero, `&raw mut STATIC` (≥1.82).

## Miri y verificación

- **Miri** **[nightly]** interpreta MIR y detecta UB: accesos fuera de límites, uso tras liberación, lectura de memoria sin inicializar, violaciones de aliasing y data races. Instálalo con `rustup +nightly component add miri` y corre `cargo +nightly miri test`. Es lento y no ejecuta FFI real: prueba la capa Rust.
- No hay equivalente estable completo. En estable se complementa con sanitizers **[nightly]** (`-Zsanitizer=address`), `debug_assert!` en las invariantes, fuzzing y revisión estricta de cada `// SAFETY:`.
- Modelos de aliasing: por defecto Stacked Borrows; Tree Borrows (`MIRIFLAGS="-Zmiri-tree-borrows"`) es más reciente y menos restrictivo para ciertos patrones con `UnsafeCell` y punteros derivados de referencias. Un código sano pasa bajo ambos. Cuál es el modelo por defecto del Miri más reciente: sin verificar.
- Miri sin verificar: no estaba instalado al escribir estas notas.
- Lints recomendados donde haya `unsafe`: `undocumented_unsafe_blocks = "deny"`, `missing_safety_doc`, `multiple_unsafe_ops_per_block = "warn"`, `unsafe_op_in_unsafe_fn = "deny"`, `static_mut_refs = "deny"`; `unsafe_code = "forbid"` en los crates puros.

## Strict provenance y `MaybeUninit`

- **Provenance** (APIs estables desde 1.84): un puntero es una dirección más una procedencia (qué memoria puede tocar), y el viaje `as usize` → `as *const T` la pierde. Usa `p.addr()` (solo el número), `p.with_addr(a)` y `p.map_addr(|a| …)` (cambian la dirección y conservan la procedencia) y `ptr::without_provenance::<T>(a)` para centinelas. Si el puntero debe pasar por un entero (FFI, tablas), hazlo explícito con `p.expose_provenance()` y `ptr::with_exposed_provenance(a)`. Miri con `-Zmiri-strict-provenance` rechaza los casts entero a puntero; el lint `implicit_provenance_casts` sigue inestable en 1.100.1 **[nightly]**.
- **`MaybeUninit<T>`** es la única forma válida de tener memoria posiblemente sin inicializar. Inicializa con `write` o `ptr::write`, nunca con `*p = v` (soltaría un valor anterior inexistente); llama a `assume_init` solo con todo escrito. No suelta su contenido: si un pánico interrumpe la inicialización, lo escrito se fuga, sin doble `drop` ni UB.
- `transmute` es último recurso: prefiere `from_ne_bytes`, `bytemuck` o casts de punteros.

## FFI con C

**Consumir C desde Rust.** Declara el contrato en un crate `*-sys` con `unsafe extern "C"` y, encima, un crate seguro con tipos idiomáticos (RAII para liberar, `Result` para errores).

- `bindgen` 0.73.2 (MSRV 1.71) genera las declaraciones desde cabeceras con `libclang`, en `build.rs` (salida en `OUT_DIR`) o como CLI para versionar el resultado y no exigir `libclang` al consumidor. Con el `rust_target` por defecto y `libclang` 22 emite `unsafe extern "C"`; si fijas un `rust_target` o edición anteriores, revisa el resultado. Limita con `allowlist_function`.
- Para pocas funciones, escríbelas a mano. Para las del sistema, el crate `libc` (estable 0.2.191; la 1.0 está en alpha, 1.0.0-alpha.5, y no es la versión por defecto).
- `cc` 1.15.0 compila C propio desde `build.rs`.

**Exportar Rust a C.** `cbindgen` 0.29.4 (MSRV 1.74) genera el `.h` desde tus funciones `extern "C"` y tipos `#[repr(C)]` con un `cbindgen.toml`. El crate usa `crate-type = ["cdylib"]` o `"staticlib"`. Para Python, PyO3; para C++, `cxx` 1.0.206 o `autocxx` 0.32.0.

**Cadenas C.** `core::ffi::{CStr, c_char, c_int}` y `std::ffi::CString` modelan cadenas terminadas en NUL:

- `CString::new(bytes)` valida en O(n) que no haya NUL interiores y añade el terminador. `as_ptr()` solo vale mientras el `CString` viva.
- `CStr::from_ptr(ptr)` es `unsafe`: el puntero debe ser no nulo, apuntar a una cadena terminada en NUL dentro de una única asignación y no mutarse mientras viva la referencia devuelta.
- Estructuras compartidas: `#[repr(C)]`, válido también en enums con datos (RFC 2195; `#[repr(C, u8)]` solo fija el tamaño del discriminante). Los enums sin `repr` no son FFI-safe.

**Reglas de la frontera.**

1. Ningún panic cruza `extern "C"`: códigos de error o un `enum` `#[repr(C)]` y un `last_error()` por hilo.
2. Ownership explícito, quien asigna libera. Si Rust asigna (`Box::into_raw`), exporta `*_free`; no mezcles `free()` con asignadores de Rust.
3. Tipos: `c_char` y `c_int` de `std::ffi`; `Option<&T>`, `Option<NonNull<T>>` y `Option<extern "C" fn>` tienen la ABI de un puntero nullable.
4. Hilos: documenta si el handle es `Send` o `Sync`; `unsafe impl Send` solo con justificación.

## Plantillas de build

```rust,ignore
// build.rs de un crate -sys: `bindgen = "0.73"` en [build-dependencies].
fn main() {
    println!("cargo::rerun-if-changed=wrapper.h");
    let bindings = bindgen::Builder::default()
        .header("wrapper.h")
        .allowlist_function("acme_.*") // enlaza solo lo que usas
        .generate()
        .expect("no se pudieron generar los bindings");
    let out = std::path::PathBuf::from(std::env::var("OUT_DIR").expect("OUT_DIR"));
    bindings.write_to_file(out.join("bindings.rs")).expect("escribir bindings");
}
```

```toml
# cbindgen.toml
language = "C"
include_guard = "ACME_H"
cpp_compat = true
```

## Contraste

Los ❌ completos que compilan o fallan por el motivo indicado están en [ejemplos.md](ejemplos.md): bloque `unsafe` ancho sin comprobación, `CString` temporal y `String` cruzando `extern "C"`.
