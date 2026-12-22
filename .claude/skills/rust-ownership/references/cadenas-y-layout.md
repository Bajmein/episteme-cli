# Cadenas, rutas, `Cow` y layout

## Texto

- `&[T]` es una vista contigua (puntero + longitud); `Vec<T>` son 3 `usize`; `Box<[T]>` son 2, sin capacidad sobrante.
- `str`/`&str`: UTF-8 prestado (16 bytes); `String`: `Vec<u8>` UTF-8 propietario (24 bytes). Índices y cortes son en bytes y deben caer en frontera: `&s[0..1]` entra en pánico si el primer carácter ocupa más de un byte. Usa `is_char_boundary`, `char_indices`, `get(..n)` (devuelve `Option`). `s[i]` no existe: itera con `.bytes()`, `.chars()`, `.char_indices()`. `chars().count()` cuenta puntos de código, no grafemas (`unicode-segmentation`).
- Parámetros: `&str` y `&[T]`, no `&String`/`&Vec<T>`. Retornos: `String`/`Vec<T>` si crea datos nuevos; `&'a str` ligado al origen si es una vista. `impl AsRef<str>` acepta cualquier cosa string-like sin asignar; `impl Into<String>` toma propiedad.
- Recortes que devuelven `&str` sin copiar: `strip_prefix`, `split_once`, `trim_prefix`/`trim_suffix` (≥1.100), `strip_circumfix` (≥1.98). `String::from_utf8_lossy` devuelve `Cow<str>`; `from_utf16le`/`from_utf16be` desde 1.98.

## `OsStr` y `Path`

- `OsStr`/`OsString` pueden no ser UTF-8 (Unix: bytes arbitrarios; Windows: WTF-8). Imprescindibles para argumentos de CLI, variables de entorno y nombres de fichero.
- `Path`/`PathBuf` envuelven `OsStr` con `join`, `extension`, `parent`, `components`. Nunca `to_str().unwrap()` ni pasar a `&str` solo para concatenar: `to_string_lossy()` para mostrar, `Path` para operar.
- `Path::join` con ruta absoluta descarta la base (riesgo de *path traversal*).
- `CStr`/`CString` (terminan en NUL) son para FFI.

## `Cow`

`Cow<'a, B>` es `Borrowed(&'a B)` u `Owned(B::Owned)`: devuelve la entrada sin asignar si no hay que cambiarla. Para normalización o escape con camino común sin cambios. `into_owned()` y `to_mut()` convierten. `impl Into<Cow<'a, str>>` deja pasar `&str` y `String`; `Cow<'static, str>` sirve para mensajes de error literales o dinámicos.

## `Sized`, `?Sized` y DST

Todo `T` genérico lleva `T: Sized` implícito. `str`, `[T]`, `dyn Trait` y structs con DST final no son `Sized` y solo existen tras un puntero gordo (2 × `usize`). `T: ?Sized` deja que una función acepte `String` y `str` tras `&T` o `Box<T>`.

## Layout y tamaño

`size_of::<T>()` es múltiplo de `align_of::<T>()` (potencia de dos).

- `repr(Rust)` (por defecto): sin layout garantizado, el compilador reordena campos y puede cambiarlo entre versiones.
- `#[repr(C)]`: orden de declaración y relleno de C (FFI).
- `#[repr(transparent)]`: mismo layout y ABI que su único campo no trivial (más ZST como `PhantomData`): newtypes de coste cero sobre FFI.
- `#[repr(u8)]` / `#[repr(C, u16)]`: fijan el discriminante de un `enum`.
- `#[repr(align(N))]`: sube el alineamiento; `align(64)` evita *false sharing* entre contadores atómicos.
- `#[repr(packed)]`: sin relleno; una referencia a un campo mal alineado es E0793. Desde 1.100 el lint `aligned_fields_in_packed` (deny) rechaza `repr(C, align(N))` anidado en `repr(C, packed)`; no cubre `repr(align)` genérico ni las referencias desalineadas.
- *Niche*: patrón de bits inválido que el compilador aprovecha para el discriminante de `Option`: `Option<&T>`, `Option<Box<T>>` y `Option<NonZero<u32>>` miden lo que su interior. `NonZero<T>` es genérico desde ≥1.79.
- Tamaños (64 bits): `&T`/`Box<T>` 8; `&[T]`/`&str`/`Box<dyn Trait>` 16; `String`/`Vec<T>` 24; `Option<u32>` 8. Los ZST (`()`, unit structs, `PhantomData<T>`, `[T; 0]`) miden 0.
- Pila: ≈ 8 MiB en el hilo principal en Linux y 2 MiB en hilos de `std::thread`: arrays o structs grandes por valor la desbordan, y mover un `[u8; 1 << 20]` copia 1 MiB. Ponlo en `Box`/`Vec`.
- `Vec<Struct>` contiguo es rápido; `Vec<Box<T>>` o `Vec<Rc<T>>` añade saltos de puntero.
- Fija los supuestos con `const _: () = assert!(size_of::<T>() == N);` o con tests de `size_of`/`align_of` en tipos críticos. Si el layout lo fija una cabecera de C, afirma el tamaño exacto; si es solo una guardia sobre `repr(Rust)`, usa `<=`.

Código verificado:

```rust
use std::borrow::Cow;
use std::ffi::OsStr;
use std::path::{Path, PathBuf};

pub fn normalize(s: &str) -> Cow<'_, str> {
    if s.contains('\t') {
        Cow::Owned(s.replace('\t', "    "))
    } else {
        Cow::Borrowed(s) // no allocation on the common path
    }
}

pub fn lower_extension(p: &Path) -> Option<String> {
    p.extension().and_then(OsStr::to_str).map(str::to_ascii_lowercase)
}

pub fn with_suffix(base: &Path, suffix: &str) -> PathBuf {
    let mut name = base.file_name().unwrap_or_default().to_os_string(); // OsString: UTF-8 not required
    name.push(suffix);
    base.with_file_name(name)
}

/// Cut by bytes without splitting a UTF-8 character.
pub fn safe_prefix(s: &str, max: usize) -> &str {
    let mut end = max.min(s.len());
    while !s.is_char_boundary(end) {
        end -= 1;
    }
    &s[..end]
}

/// `?Sized` lets `str` and `[u8]` through behind a reference.
pub fn byte_len<T: AsRef<[u8]> + ?Sized>(input: &T) -> usize {
    input.as_ref().len()
}
```

```rust
use core::mem::{align_of, size_of};
use core::num::NonZero;

#[repr(C)]
pub struct HeaderC {
    pub version: u8, // 3 bytes of padding
    pub len: u32,
    pub flags: u8, // 3 bytes of trailing padding
}

pub struct HeaderRust {
    pub version: u8,
    pub len: u32,
    pub flags: u8,
}

#[repr(transparent)]
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct TenantId(NonZero<u64>);

impl TenantId {
    pub const fn new(raw: u64) -> Option<Self> {
        match NonZero::new(raw) {
            Some(nz) => Some(Self(nz)),
            None => None,
        }
    }

    pub const fn get(self) -> u64 {
        self.0.get()
    }
}

// If a size grows by accident, the crate stops compiling.
const _: () = {
    assert!(size_of::<Option<TenantId>>() == size_of::<u64>()); // niche: free
    assert!(size_of::<Option<&str>>() == size_of::<&str>());
    assert!(size_of::<HeaderC>() == 12 && align_of::<HeaderC>() == 4);
    assert!(size_of::<HeaderRust>() <= 8); // reordered: a guard, not a guarantee
};
```

Verificado en diciembre de 2026 con Rust 1.100.1; confirma la versión actual de `unicode-segmentation` antes de añadirlo.
