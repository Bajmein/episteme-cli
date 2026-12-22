---
name: rust-async
description: "Concurrencia en Rust: hilos, thread::scope, canales, Mutex, atómicos, rayon, Future, tokio, spawn, spawn_blocking, select!, cancel-safety, JoinSet, apagado ordenado. Úsala al escribir código async o paralelo. No cubre axum, reqwest ni sqlx (rust-services) ni Send/Sync (rust-types)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---

# rust-async

Concurrencia en Rust estable (edición 2024): hilos del SO, rayon, `Future`, tokio, `select!` y apagado ordenado.
Ante un problema nuevo, elige antes el modelo (tabla de Decidir) y luego aplica las reglas.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-35** · Paralelismo local sobre datos prestados → `thread::scope` (≥1.63), o `rayon` si es CPU-bound sobre colecciones; no `thread::spawn` + `Arc<Mutex>`. Motivo: sin `'static` ni `Arc`, el scope une los hilos.
- **R-36** · Un guard de `Mutex`/`RwLock` o un `RefCell::borrow` cruza un `.await` → suéltalo antes (ámbito o `drop`); `tokio::sync::Mutex` solo si el lock debe cruzar el await; nunca `Rc` ni guards `!Send` en un future que se lanza con `spawn`. Motivo: el future deja de ser `Send` y hay riesgo de deadlock (`clippy::await_holding_lock`, `await_holding_refcell_ref`).
- **R-37** · Código bloqueante en una tarea async (`thread::sleep`, `std::fs`, `reqwest::blocking`, CPU largo) → `spawn_blocking`, rayon + `oneshot`, o el equivalente async. Motivo: congela un worker; con `current_thread`, todo el runtime.
- **R-38** · `tokio::spawn` o `thread::spawn` por cada entrada externa, o `JoinHandle` descartado → acota con `Semaphore`, `JoinSet` o `buffer_unordered(n)` y comprueba `JoinError`. Motivo: DoS autoinfligido y panics perdidos.
- **R-39** · Rama de `select!` con `read_exact`, `write_all`, `Mutex::lock` o `Semaphore::acquire` → mueve la operación a una tarea propia y selecciona sobre su canal, o justifica con `// cancel-safe: <motivo>`. Motivo: `select!` suelta los futures perdedores: `read_exact` y `write_all` pierden datos; `Mutex::lock` y `Semaphore::acquire` pierden su turno en la cola.
- **R-40** · Canal entre productor y consumidor desiguales → canal acotado (`sync_channel(n)`, `tokio::sync::mpsc::channel(n)`); varios consumidores con `crossbeam-channel` (0.5), no `std::sync::mpmc`. Motivo: contrapresión y sin fugas; `mpmc` es **[nightly]** (E0658 en 1.100.1).
- **R-49** · Servicio o proceso de larga vida con tareas async → apagado ordenado: `CancellationToken` (tokio-util 0.7) propagado a las tareas, `JoinSet` o `TaskTracker` para esperarlas, captura de SIGTERM y Ctrl-C, y plazo de drenado acotado; en axum, `with_graceful_shutdown`. Motivo: sin él se pierden las peticiones en vuelo y quedan tareas huérfanas; la cancelación es cooperativa y el plazo evita colgar el despliegue.

## Decidir

| Escenario | Por defecto | Alternativa | Motivo |
|---|---|---|---|
| Paralelismo local sobre datos prestados | `thread::scope` | `rayon` si es CPU-bound sobre colecciones | Sin `'static` ni `Arc` |
| CPU-bound sobre iteradores | `rayon` `par_iter` | `thread::scope` manual | Work-stealing y dimensionado automático |
| Muchas tareas de I/O | tokio + `JoinSet` | `smol` (menos ecosistema) | Compatible con reqwest, axum, sqlx |
| Sin I/O concurrente real (CPU, I/O secuencial) | hilos, `thread::scope` o rayon | — | Async no aporta nada |
| CLI de vida corta o tests | `current_thread` | multi-hilo | Arranque barato, acepta futures `!Send`, `start_paused` |
| Canal sync con un consumidor | `std::sync::mpsc` (`sync_channel`) | `crossbeam-channel` si hay varios consumidores o `select!` | `mpmc` de std es **[nightly]** |
| Canal MPMC entre sync y async | `flume` (`into_recv_async`) | `crossbeam-channel` + `tokio::sync::mpsc` | Puente sin hilo intermedio |
| Lock a través de `.await` | `tokio::sync::Mutex` | rediseñar con canal o actor | El guard std no debe cruzar un await |
| Lock sin await dentro | `std::sync::Mutex` | `parking_lot` solo por sus extras | Más simple; sin dependencia |
| Estado global perezoso | `LazyLock` (≥1.80) / `OnceLock` (≥1.70) | — | No `lazy_static` ni `once_cell` |
| Trabajo bloqueante en async | `spawn_blocking` | rayon + `oneshot` si es CPU sostenido | Libera los workers |
| Trait con métodos async | `async fn` nativo (≥1.75) | `async-trait` solo si hace falta `dyn` | Sin `Box` por llamada |

## Gotchas

- `std::sync::MutexGuard` no es `Send`: retenerlo a través de `.await` da un error críptico en `tokio::spawn`. Aun con guards `Send` (parking_lot) puede haber deadlock.
- `async fn` en traits (≥1.75) no deja expresar `Send` en el future devuelto (return-type notation sigue **[nightly]**). En librerías públicas, `-> impl Future<Output = T> + Send` en la firma del trait.
- `select!` en un bucle recrea los futures y pierde su progreso: crea el future fuera, `tokio::pin!` y `&mut fut`.
- `select!` con todas las ramas deshabilitadas por `if cond` y sin `else` hace panic. `biased;` evita que el apagado pase hambre.
- Un `async fn` propio solo es cancel-safe si todos sus `.await` intermedios lo son. `recv`, `accept`, `read`, `CancellationToken::cancelled` y `sleep` sí lo son.
- `spawn_blocking` no se puede cancelar una vez iniciado: un `abort` o un `timeout` no lo detienen.
- Un `Sender` olvidado en el hilo principal impide que `for x in rx` termine: suelta los emisores sobrantes antes de consumir.
- `interval` dispara de inmediato y su `MissedTickBehavior` por defecto es `Burst`: usa `Delay` o `Skip` si un tick tardío no debe recuperarse a ráfagas.
- `#[tokio::test(start_paused = true)]` exige la feature `test-util` (sin ella no compila).
- Un `Pending` sin haber registrado el `Waker` cuelga la tarea para siempre.
- Edición 2024: los temporales del final de un bloque se sueltan antes que los locales; no apoyes la lógica de locks en eso, suelta el guard a mano.
- `Mutex` dentro de una closure de `par_iter` anula la ganancia; con trabajo diminuto por elemento, el iterador secuencial gana (mide).
- `Condvar` siempre con `wait_while` o bucle: los despertares espurios son legales.
- `tokio::fs` usa `spawn_blocking` por dentro: con muchos ficheros pequeños, agrúpalos en un solo `spawn_blocking`.
- `Ordering`: `Relaxed` para contadores independientes; `Release`/`Acquire` para publicar datos; `SeqCst` solo con orden total entre varias variables. Ante la duda, `Mutex`.
- Un `Mutex` async no sustituye a un canal: si varias tareas mutan estado, un actor (tarea + `mpsc`) evita retener el guard.
- `lock().unwrap()` propaga el pánico de otro hilo; si el invariante tolera datos a medias, `unwrap_or_else(PoisonError::into_inner)`.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-CONC-01 | CRITICAL | `cargo clippy -- -D warnings` (`await_holding_lock`) | Aviso silenciado o sin resolver, o `MutexGuard`/`Rc`/`RefCell::borrow` vivo a través de un `.await` en un future lanzado con `spawn`. |
| CR-CONC-02 | CRITICAL | revisión manual (`tokio-console` ayuda a ver tareas lentas) | Código bloqueante en una tarea async sin `spawn_blocking`. |
| CR-CONC-03 | WARNING | revisión | `select!` con una rama no cancel-safe y sin comentario `// cancel-safe:`. |
| CR-CONC-04 | WARNING | revisión | `JoinHandle` descartado, o `tokio::spawn` sin límite sobre entrada externa. |
| CR-CONC-05 | WARNING | revisión | Canal no acotado sin justificación escrita, o `std::sync::mpmc` en código estable. |
| CR-CONC-08 | WARNING | revisión | `unwrap()` sobre `lock()` donde el invariante tolera envenenamiento, o doble lock sin orden global fijo. |
| CR-CONC-09 | WARNING | `cargo +nightly miri test` (necesita nightly con `miri`); `loom` con `RUSTFLAGS="--cfg loom"` | Atómicos con `Ordering` no justificado (`SeqCst` por inercia, `Relaxed` publicando datos) y sin Miri ni loom. |
| CR-CONC-10 | SUGGESTION | revisión | `async-trait` sin necesidad de `dyn`, o `\|x\| async move` donde `async \|x\|` (≥1.85) evitaría clonar. |

Verificación general: `cargo clippy --all-targets -- -D warnings` limpio y `cargo test`.

## Referencias

- [references/hilos-rayon.md](references/hilos-rayon.md): `thread::scope`, canales, locks, `Ordering` y rayon en detalle. Ábrelo al elegir canal, escribir atómicos o paralelizar con rayon.
- [references/async-tokio.md](references/async-tokio.md): `Future`/`Pin`/`Waker`, runtime, tareas, tabla de cancel-safety, apagado y reloj pausado. Ábrelo al tocar `select!` o el apagado.
- [references/ejemplos.md](references/ejemplos.md): snippets verificados de hilos, rayon, `Future` a mano, prueba con `start_paused` y el contraste ❌/✅. Ábrelo para copiar un patrón.
- [references/ejemplos-tokio.md](references/ejemplos-tokio.md): `JoinSet` + `Semaphore`, `spawn_blocking`, `select!` con token, `oneshot` + `timeout`, async closures, apagado con `TaskTracker`. Ábrelo al escribir tareas o el apagado.

## Skills hermanas

- `rust-types`: `Send`/`Sync`, GATs, `impl Trait`, typestate.
- `rust-services`: axum, tower, reqwest, sqlx y tracing sobre tokio.
- `rust-ownership`: `Rc`/`Arc`, mutabilidad interior y préstamos.
- `rust-testing`: nextest, Miri, benchmarks y clippy en CI.
