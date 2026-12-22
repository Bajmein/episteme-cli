---
name: rust-ownership
description: "Ownership y préstamos en Rust: move, Copy, Clone, &/&mut, lifetimes, errores del borrow checker (E0382, E0502, E0499), Drop/RAII, Box, Rc/Arc/Weak, RefCell, Cell, OnceLock, Cow, &str vs String, Path. No cubre traits (rust-traits), Send/Sync (rust-types) ni hilos/async (rust-async)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---

# rust-ownership

Propiedad, préstamos, lifetimes, RAII, punteros inteligentes (`Box`, `Rc`, `Arc`, `Weak`), mutabilidad interior y la forma de pasar texto y rutas.
Baseline Rust 1.100, edición 2024.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-04** Estado global o inicialización perezosa → `LazyLock`/`OnceLock` (≥1.80), atómicos o `Mutex`. Nunca `lazy_static`, `once_cell` ni `static mut`; con punteros crudos, `&raw mut`. Motivo: seguro entre hilos; en la edición 2024 `static_mut_refs` deniega las referencias a `static mut`.
- **R-05** Firma con `&String`, `&Vec<T>` o `&Box<T>` → pide `&str`, `&[T]` o `&T`. Más general y sin coste (`clippy::ptr_arg`, `borrowed_box`).
- **R-06** Un `.clone()` solo «para que compile» → antes acorta el préstamo (NLL), divide con `split_at_mut`/`split_first_mut`/campos disjuntos/`iter_mut`, usa `mem::take` o índices. Clona solo si hacen falta dos dueños. Motivo: el clon tapa un diseño de propiedad dudoso. Clonar `Rc`/`Arc` es un contador: vale.
- **R-07** `Rc<RefCell<T>>` o `Arc<Mutex<T>>` por defecto, o árbol/grafo con referencia al padre → rediseña (`&mut` hacia abajo, mensajes, arena o `Vec` con ids tipados). Si se queda, justifícalo en un comentario y pon `Weak` hacia arriba. Motivo: `RefCell` convierte un error de compilación en pánico; los ciclos de `Rc` filtran memoria sin aviso.
- **R-08** Cortar `&str` por bytes o convertir rutas con `to_str().unwrap()` → `get(..)`, `is_char_boundary`, `to_string_lossy`, o conserva `Path`/`OsStr`. Motivo: pánico fuera de frontera UTF-8; las rutas pueden no ser UTF-8.
- **R-09** Guard de recurso (`MutexGuard`, `RefMut`, tu tipo con `Drop`) → `let _g = …`, nunca `let _ = …`. Motivo: `_` destruye el valor al instante y no protege nada (en rustc, `let_underscore_lock`, deny por defecto). Si el guard tiene `commit(self)`, que consuma el estado.

## Decidir

| Necesidad | Elige |
|---|---|
| Solo leer texto o secuencia | `&str` / `&[T]` |
| Guardar o consumir el dato | `T` por valor (`impl Into<String>` si es texto) |
| Mutar un valor del llamador | `&mut T` |
| Devolver un dato que no existía antes | `String`/`Vec<T>`/`Box<T>`: una referencia no vive más que su origen |
| Cadena que a veces cambia | `Cow<'_, str>` |
| Genérico que acepta `str`, `[u8]`, `Path` | `T: AsRef<..> + ?Sized` tras `&T` |
| Propiedad compartida, un hilo | `Rc<T>` (+ `Weak` hacia arriba) |
| Propiedad compartida, varios hilos | `Arc<T>`; mutable: `Arc<Mutex<T>>`/`Arc<RwLock<T>>` |
| Datos locales prestados a hilos | `std::thread::scope`: sin `Arc` ni `'static` |
| Contador o bandera `Copy` mutable por `&self` | `Cell<T>` / `AtomicXxx` |
| Valor calculado una vez | un hilo `OnceCell`/`LazyCell`; compartido o `static`: `OnceLock`/`LazyLock` |
| Tipo recursivo o `dyn Trait` propio | `Box<T>` / `Box<dyn Trait>` |
| Rutas y nombres de fichero | `&Path` / `PathBuf` / `OsStr` |
| Struct que cruza FFI | `#[repr(C)]`; newtype: `#[repr(transparent)]` |
| Contadores atómicos de hilos distintos | `#[repr(align(64))]` por contador (evita *false sharing*) |

## Gotchas

- **`unsafe` no apaga el borrow checker.** Un E0499, E0502 o E0505 no se arregla con `unsafe` ni con punteros crudos: divide el préstamo (`split_at_mut`, campos disjuntos), usa índices, `mem::take` o `Cell`/`RefCell`. Cuándo `unsafe` es legítimo: `rust-errors-unsafe`.
- **Move, Copy, Clone.** Mover es un `memcpy` de la cabecera: barato. `Copy` es compromiso de API (quitarlo rompe a los usuarios): solo en tipos pequeños y sin recursos; un tipo con `Drop` no puede ser `Copy`. No se mueve fuera de `&` ni de `v[i]`: `mem::take`/`replace`, `Option::take`, `swap_remove`, `drain` o `into_iter()`.
- **Reborrow.** Pasar un `&mut T` a una función que espera `&mut T` no lo mueve: se reborrowea y vuelve a estar disponible. `&mut` no es `Copy`.
- **Una anotación `'a` no alarga nada**: describe una relación entre préstamos. Con NLL el préstamo dura hasta su último uso, no hasta el final del bloque.
- **Struct con referencia.** Los métodos que devuelven datos del origen devuelven `&'a str` (lifetime del struct), no el de `&mut self`, o el resultado bloquea el siguiente `&mut self` (ver `Parser::next_token`).
- **`T: 'static` es una cota, no una referencia estática**: la cumple todo tipo dueño (`String`, `Arc<Config>`, `i32`). Lo exigen `thread::spawn` y `tokio::spawn`. No pidas `&'static` donde bastaba la cota: acabas en `Box::leak`. `Box::leak` es para datos que viven todo el programa; si vas a liberar el valor, usa `Box::into_raw` y después `Box::from_raw`.
- **Edición 2024: `impl Trait` de retorno captura todos los lifetimes en alcance.** Tras migrar es la causa típica de «borrowed value does not live long enough»; recorta con `+ use<>` o `use<T>` (≥1.82; en traits ≥1.87).
- **Edición 2024: temporales.** Los de la expresión final se sueltan antes que los locales (`tail_expr_drop_order`) y los de `if let` antes del `else` (`if_let_rescope`): `if let Some(v) = m.lock().unwrap().take() { … } else { m.lock() … }` era un *deadlock* en 2021 y funciona en 2024.
- **Sintaxis oculta (≥1.89).** `mismatched_lifetime_syntaxes` (warn): escribe `Iter<'_, T>`, no `Iter<T>`.
- **Problema #3 de NLL** (devolver `&V` en una rama y mutar en la otra) da E0502 en stable. Usa `entry` o `contains_key` + índice. Polonius lo acepta solo en `[nightly]`; no es estable a diciembre de 2026.
- **Autorreferencia no se expresa con lifetimes.** Usa índices, `Rc`/`Arc`, arena (`typed-arena`, `bumpalo`) o `Pin`; `ouroboros`/`self_cell` solo tras rediseñar.
- **Orden de Drop.** Locales: inverso al de declaración. Campos y elementos de `Vec`: en orden de declaración. Temporales: al final de su sentencia. `let _x` vive hasta el final del ámbito; `let _` suelta ya.
- **No dependas de `Drop` para la corrección** (liberar un lock distribuido): no corre con `panic = "abort"`, `process::exit`, `mem::forget` ni ciclos de `Rc`. `Drop` es síncrono: el cierre con I/O asíncrono es un `async fn close(self)` explícito, con `Drop` solo de red de seguridad.
- **`DropGuard` (≥1.100, `std::mem::DropGuard`)** ejecuta una clausura al soltarse; `DropGuard::dismiss` la cancela y devuelve el valor. Sustituye al crate `scopeguard` para *rollback*.
- **Ciclos de `Rc`/`Arc`** nunca se liberan (seguro, no UB). `Rc` hacia abajo, `Weak` hacia arriba; en tests, `strong_count`/`weak_count`.
- **`RefCell` mueve el error a un pánico** (`BorrowMutError`). Limita el `Ref`/`RefMut` con un bloque, no lo cruces con una llamada que pueda tocar la celda ni con un `.await`; `try_borrow_mut` devuelve `Result`.
- **`Box::new([0u8; 1 << 20])`** puede construir el array en la pila: usa `vec![0u8; N].into_boxed_slice()`.
- **`Box::map`/`Rc::map`/`Arc::map` (≥1.100)** son funciones asociadas (`Box::map(b, f)`). El contrato de reutilizar la asignación no está documentado: no dependas de él. La API de allocators (`Box::new_in`) es estable, pero es para sistemas, no para aplicaciones.
- **Texto.** Índices y cortes son en bytes y deben caer en frontera de carácter; `chars().count()` cuenta puntos de código, no grafemas (`unicode-segmentation`). `Path::join` con una ruta absoluta descarta la base: valida las entradas externas.
- **`#[repr(packed)]`**: una referencia a un campo mal alineado es E0793 (error, no lint); copia el campo o usa `ptr::read_unaligned`. `repr(Rust)` reordena campos y su layout no está garantizado.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-MEM-01 | WARNING | `cargo clippy` (`ptr_arg`, `borrowed_box`); no mira campos de struct ni `impl` de traits ajenos | Firma con `&String`, `&Vec<T>` o `&Box<T>` (R-05). |
| CR-MEM-02 | WARNING | `cargo clippy -W clippy::redundant_clone` (nursery; `clone_on_copy` ya avisa); revisión manual del resto: un `.clone()` que ahorra un préstamo no lo detecta ningún lint | `.clone()` sin razón de propiedad donde cabe un préstamo; clonar `Rc`/`Arc` no cuenta (R-06). |
| CR-MEM-03 | WARNING | `cargo clippy -W clippy::rc_mutex -W clippy::rc_buffer` (restriction) solo ve `Rc<Mutex<_>>` y `Rc<String>`/`Rc<Vec<_>>`; revisión manual: busca `Rc<RefCell<` y `Arc<Mutex<` en firmas públicas y campos | `Rc<RefCell<_>>` o `Arc<Mutex<_>>` por defecto, sin justificar, en firma pública o como grafo (R-07). |
| CR-MEM-04 | CRITICAL | `cargo clippy -- -D warnings` (`static_mut_refs`, error en 2024) para el `static mut`; revisión manual para los ciclos: busca `Rc<RefCell<Option<Rc<` o hijos y padre ambos con `Rc`, y que haya un test de `strong_count`/`weak_count` | Ciclo de `Rc`/`Arc` sin `Weak`, o referencia a un `static mut` (R-04, R-07). |
| CR-MEM-05 | CRITICAL | `cargo clippy` (`await_holding_lock`, `await_holding_refcell_ref`); la llamada reentrante a un `RefCell` es revisión manual: mira qué funciones llamas con un `RefMut` vivo | Guard de lock cruzando un `.await`, o `RefCell` prestado con una llamada reentrante. |
| CR-MEM-06 | WARNING | `cargo clippy -W clippy::string_slice` (restriction) para cortes; revisión manual: `grep -rn 'to_str()'` sobre rutas | Corte de `&str` por bytes sin comprobar la frontera, o `to_str().unwrap()` sobre `Path` (R-08). |
| CR-MEM-07 | WARNING | revisión | `T: 'static` o `&'static` sin necesidad; `Box::leak` seguido de liberación manual. |
| CR-MEM-08 | CRITICAL | revisar `panic = "abort"` en `[profile]` de `Cargo.toml` | Un `Drop` necesario para la corrección (no solo limpieza) con `panic = "abort"` posible. |
| CR-MEM-09 | WARNING | `cargo build` (`let_underscore_lock`) | `let _ = guard;`: el guard se destruye al instante (R-09). Con un `MutexGuard` ya es error de compilación por el lint de rustc (deny); el nivel WARNING se conserva porque otros guards con `Drop` no los cubre. |
| CR-MEM-10 | SUGGESTION | `cargo clippy` (`large_enum_variant`) y `-W clippy::large_types_passed_by_value` (pedantic); el test de `size_of` es revisión manual | Tipo crítico sin test de `size_of`, o arrays grandes pasados por valor. |

Verificar todo: `cargo clippy --all-targets -- -D warnings`. No son por defecto y se activan con `-W` o en `[lints.clippy]`: `redundant_clone` (nursery), `rc_mutex`, `rc_buffer` y `string_slice` (restriction), `large_types_passed_by_value` (pedantic). `cargo +nightly miri test` detecta lecturas inválidas y fugas en `unsafe`.

## Referencias

- [references/prestamos-y-lifetimes.md](references/prestamos-y-lifetimes.md): abre al pelear con el borrow checker, anotar lifetimes, mover fuera de referencias o migrar a la edición 2024.
- [references/raii-y-drop.md](references/raii-y-drop.md): abre para orden de Drop, guards, `DropGuard`, `mem::forget` y `Drop` con `async`.
- [references/punteros-y-mutabilidad.md](references/punteros-y-mutabilidad.md): abre para elegir `Box`/`Rc`/`Arc`/`Weak`, ciclos, `Cell`/`RefCell`/`OnceLock` y las APIs de 1.100.
- [references/cadenas-y-layout.md](references/cadenas-y-layout.md): abre para `&str`/`String`/`OsStr`/`Path`, `Cow`, `?Sized`, `repr` y tamaños.
- [references/ejemplos.md](references/ejemplos.md): snippets compilados y contrastes ❌/✅ para copiar el patrón.

## Skills hermanas

- `rust-traits`: conversiones (`From`, `AsRef`, `Into`), derive y `dyn` o genéricos.
- `rust-types`: varianza, `Send`/`Sync`, `impl Trait` en profundidad, typestate.
- `rust-async`: hilos, `Arc<Mutex<_>>` en concurrencia, guards y `.await`.
- `rust-errors-unsafe`: `unsafe`, `ManuallyDrop` en FFI, `mem::forget` y UB.
