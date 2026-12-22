# Hilos, canales, locks, atómicos y rayon

Versiones verificadas en diciembre de 2026: rayon 1.12, crossbeam-channel 0.5.17, flume 0.12. Confirma la versión actual antes de fijarla.

## Elegir el modelo

Tres herramientas, tres problemas: `std::thread` para pocas tareas largas o bloqueantes; `rayon` para paralelismo de datos CPU-bound; async/tokio para muchísimas tareas ligadas a I/O. Mezclarlos es normal, pero cada frontera cuesta (`spawn_blocking`, `rayon::spawn` + `oneshot`).

## thread::scope (≥1.63)

- Opción por defecto para paralelismo local: los hilos toman prestado del stack (`&datos`); el scope los une antes de volver. Sin `Arc` ni `'static`.
- `thread::spawn` exige `F: 'static`: obliga a `move` o `Arc`.
- Si un hilo del scope hace panic y nadie hace `join`, el scope propaga el panic al salir.
- Un hilo por tarea sin límite es un anti-patrón: acota con un pool, `rayon` o el tamaño del lote.

## Canales

- `std::sync::mpsc`: multiproductor, **un** consumidor. Desde 1.67 usa la implementación de crossbeam. `sync_channel(n)` es acotado (contrapresión); `channel()` es no acotado y crece sin límite.
- `std::sync::mpmc` sigue **[nightly]** (`mpmc_channel`, rust-lang/rust#126840): E0658 en 1.100.1. En estable, `crossbeam-channel` (`bounded`/`unbounded`, `select!`, receptores clonables).
- `flume` 0.12 (MPMC ligero, sin `unsafe` público) trae el puente sync↔async `into_send_async`/`into_recv_async`: útil cuando un hilo de `rayon` o `std::thread` alimenta tareas de tokio, sin hilo intermedio.
- Cerrar el canal es la señal de fin: al soltar todos los `Sender`, `for x in rx` termina. Un `Sender` olvidado en el hilo principal lo cuelga: haz `drop` de los emisores sobrantes antes de consumir.
- `send` devuelve `Err` si no quedan receptores: trátalo como «apagado», no como bug.
- Todo canal no acotado lleva un comentario que justifique el límite (la entrada está acotada por otra vía).

## Mutex, RwLock, Condvar, OnceLock, LazyLock

- `lock()` devuelve `Err(PoisonError)` si otro hilo hizo panic con el guard tomado. `unwrap()` propaga ese pánico; si el invariante tolera datos a medias, `unwrap_or_else(PoisonError::into_inner)`.
- `parking_lot` solo por sus extras (sin envenenamiento, guards mapeables, detección de deadlock), no por «velocidad»: el valor por defecto es `std`.
- Sección crítica corta, sin I/O ni llamadas a código desconocido dentro. Prefiere compartir mensajes (canales) a compartir memoria.
- Dos locks a la vez exigen un orden global fijo; si no, deadlock.
- `Condvar` siempre con bucle o `wait_while`: los despertares espurios son legales.
- `OnceLock<T>` (≥1.70) y `LazyLock<T>` (≥1.80) reemplazan a `lazy_static` y `once_cell`.
- Edición 2024: los temporales de la expresión final de un bloque se sueltan antes que los locales, y `if let` suelta sus temporales antes del `else`. Elimina una clase de deadlocks, pero no apoyes la lógica de locks en eso: suelta el guard explícitamente (`drop(g)` o un ámbito).
- `Rc`/`RefCell` entre hilos no compila (no son `Send`/`Sync`).

## Atómicos y Ordering

Modelo de memoria de C++20.

| Orden | Garantiza | Úsalo para |
|---|---|---|
| `Relaxed` | Solo la atomicidad de esa operación | Contadores y métricas independientes |
| `Release` (escritura) + `Acquire` (lectura) | *Happens-before*: lo escrito antes del `store(Release)` es visible tras observar el valor con `load(Acquire)` | Publicar datos, banderas de estado |
| `AcqRel` | Ambos, en read-modify-write (`fetch_add`, `compare_exchange`) | RMW que publica y consume |
| `SeqCst` | Orden total global; sobrecoste medible en ARM/POWER | Solo con varias variables que exigen orden total, y sabiendo por qué |

Ante la duda, un `Mutex` es correcto y casi siempre lo bastante rápido. Atómicos complejos: pruébalos con `loom` o Miri.

- `loom`: dependencia de desarrollo; el código bajo prueba importa los tipos de `loom::sync::*` y `loom::thread` en lugar de los de `std` (con `#[cfg(loom)]`), y la prueba corre dentro de `loom::model(|| { .. })`, que explora los interleavings. Se activa con `RUSTFLAGS="--cfg loom" cargo test --release`; declara `[lints.rust] unexpected_cfgs = { level = "warn", check-cfg = ['cfg(loom)'] }` en `Cargo.toml` para que `cfg(loom)` no avise. Verificado: compila con y sin `--cfg loom`; no ejecuté `loom::model`.
- Miri: `cargo +nightly miri test`; exige el toolchain nightly con el componente `miri` (`rustup +nightly component add miri`).

## rayon

- `.iter()` pasa a `.par_iter()` sobre un pool global de work-stealing dimensionado por `available_parallelism`: `par_iter`, `par_chunks`, `par_sort`, `join`, `scope`.
- Las closures son `Send + Sync` y no dependen del orden de ejecución (el orden de `collect` en `Vec` sí se conserva).
- `sum`/`reduce` exigen operación asociativa. Un `Mutex` dentro de una closure paralela anula la ganancia: usa `map` + `reduce`/`collect`.
- No bloquees el pool con I/O. Desde async, puente con `rayon::spawn` + `oneshot`.
- Limitar hilos: `ThreadPoolBuilder::new().num_threads(n).build_global()` una sola vez al arranque, o un pool local con `pool.install(|| ..)`.
- Con trabajo diminuto por elemento (decenas de microsegundos por lote, o menos de unos miles de elementos) repartir cuesta más que ganar: un iterador secuencial gana. Mide con un benchmark.
