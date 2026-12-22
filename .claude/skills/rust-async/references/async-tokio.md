# Future, tokio, select! y apagado

Versiones verificadas en diciembre de 2026: tokio 1.55 (MSRV 1.85), tokio-util 0.7.20. Confirma la versión actual antes de fijarla.

## Future, Pin y Waker

- Un `async fn` devuelve un `Future`: máquina de estados **inerte** hasta el `poll`. Olvidar el `.await` es el bug clásico (`unused_must_use` lo atrapa).
- Contrato de `poll`: si devuelves `Poll::Pending`, registra antes el `Waker` del `Context`; sin él la tarea se cuelga para siempre.
- `Pin` evita mover un future autorreferencial tras el primer `poll`. En la práctica: `Box::pin(fut)` o `std::pin::pin!(fut)` (≥1.68) cuando necesitas `Unpin` o `dyn`.
- Edición 2024: `Future` e `IntoFuture` están en el prelude.
- **Async closures** (`async |x| ..`, `AsyncFn`/`AsyncFnMut`/`AsyncFnOnce`), ≥1.85: el future puede tomar prestado de la captura, cosa que `|x| async move {..}` no permite. Úsalas en parámetros `F: AsyncFnMut(..)`.
- **`async fn` en traits**, ≥1.75. El future devuelto no tiene un bound `Send` expresable en el trait (return-type notation sigue **[nightly]**, sin verificar su estado exacto). Para librerías públicas que deban ser `Send`: `-> impl Future<Output = T> + Send` en la firma, o la macro `trait-variant` (0.1.3): `#[trait_variant::make(SendSvc: Send)] trait Svc { async fn get(&self) -> u32; }` genera `SendSvc` con el bound `Send`, y los tipos implementan `SendSvc` (verificado). Con un tipo concreto que no se lanza con `spawn`, basta `async fn` nativo. `async-trait` solo si necesitas `dyn Trait` con métodos async.
- Cancelar un future es soltarlo. Cada `.await` es un punto de cancelación: entre dos `.await` el código es atómico respecto a la cancelación; una operación de varios pasos a medias, no.
- tokio es el valor por defecto del ecosistema (reqwest, axum, sqlx). `smol` es una alternativa ligera con menos compatibilidad. Una librería agnóstica no fija el ejecutor.

## Runtime

- `#[tokio::main]` crea un runtime multi-hilo (un worker por núcleo). En CLIs pequeñas o tests, `#[tokio::main(flavor = "current_thread")]`: acepta futuros `!Send`, y simplifica `start_paused`.
- Para controlar el arranque (`worker_threads`, `max_blocking_threads`, nombres de hilo): `tokio::runtime::Builder`.
- Features mínimas: `rt-multi-thread`, `macros`, `net`, `time`, `sync`, `signal`, `fs`. `full` sirve en aplicaciones, no en librerías.
- Sin async cuando no hay I/O concurrente real: hilos, `thread::scope` o rayon. Async no aporta en CPU-bound ni en I/O secuencial.

## Tareas y bloqueo

- `tokio::spawn` exige `Send + 'static`. Un `JoinHandle` descartado calla errores y panics: usa **`JoinSet`** (dueño del grupo; `join_next`, `abort_all`; al soltarlo aborta las pendientes) y comprueba `JoinError`.
- Concurrencia acotada: `Semaphore` (`acquire_owned` dentro de la tarea) o `buffer_unordered(n)` de `futures`. Spawnear sin límite ante entrada externa es un DoS autoinfligido.
- «Bloqueante» = pasar de ~10-100 µs entre dos `.await` (regla de Alice Ryhl, ryhl.io/blog/async-what-is-blocking). Los workers solo ceden el hilo en un `.await`. Con `current_thread`, bloquear congela todo el runtime.
- `spawn_blocking` para trabajo síncrono corto. Una vez iniciadas, las tareas del pool bloqueante **no se cancelan**. Para CPU sostenido: rayon + `oneshot` o un pool dedicado.
- `tokio::fs` delega en `spawn_blocking`: con muchos ficheros pequeños, agrupa en un solo `spawn_blocking`.
- `std::sync::MutexGuard` no es `Send`: retenerlo a través de `.await` hace el future `!Send` y `tokio::spawn` falla con un error críptico. Aun siendo `Send` (guards de `parking_lot`), puede dar deadlock. `clippy::await_holding_lock` y `await_holding_refcell_ref` están activos por defecto.

## tokio::sync

`mpsc` (acotado: elige capacidad), `oneshot` (petición/respuesta), `broadcast`, `watch` (último valor; ideal para configuración y apagado), `Notify`, `Semaphore`, `Mutex` (async, solo si el guard debe cruzar un `.await`; si no, `std::sync::Mutex` es más simple y rápido).

## select! y cancel-safety

`select!` espera varios futures y, al terminar uno, **suelta los demás**. Si uno soltado ya había consumido parte de su entrada, se pierde.

| Cancel-safe | No cancel-safe |
|---|---|
| `mpsc::Receiver::recv`, `broadcast::Receiver::recv`, `watch::Receiver::changed` | `read_exact`, `read_to_end`, `read_to_string`, `write_all`: pierden datos |
| `TcpListener::accept`, `AsyncReadExt::read`, `AsyncWriteExt::write`, `StreamExt::next` | `Mutex::lock`, `RwLock::read/write`, `Semaphore::acquire`, `Notify::notified`: pierden su turno en la cola |
| `CancellationToken::cancelled`, `sleep` | Un `async fn` propio con algún `.await` intermedio no cancel-safe |

- Un `async fn` compuesto propio solo es cancel-safe si todos sus `.await` intermedios lo son: no lo des por hecho.
- Un `select!` en un bucle **recrea** los futures y pierde su progreso: crea el future fuera, fíjalo con `tokio::pin!(fut)` y usa `&mut fut`; o mueve la operación no cancel-safe a una tarea propia y selecciona sobre su canal.
- `biased;` fuerza el orden de sondeo (para que el apagado no pase hambre ante un flujo ocupado). `if cond` en una rama la deshabilita; si se deshabilitan todas y no hay `else`, `select!` hace panic.
- Anota cada rama dudosa con `// cancel-safe: <motivo>`.

## Apagado ordenado

1. Fuente de parada: `signal::ctrl_c`, `SIGTERM` con `signal::unix` y/o un `CancellationToken` de `tokio-util`. En contenedores `SIGTERM` es la señal normal: manejarla es obligatorio, no solo Ctrl-C.
2. Distribuirla a las tareas: `token.child_token()` o `watch`.
3. Dejar de aceptar trabajo nuevo (en axum, `with_graceful_shutdown`).
4. Drenar lo en vuelo con un **plazo** (`timeout`) sobre `TaskTracker::wait()` o `JoinSet::join_next`.
5. Con `JoinSet`, abortar lo que quede (`shutdown().await`). `TaskTracker` no aborta: al vencer el plazo solo dejas de esperar y las tareas siguen hasta que termine el proceso o se suelte el runtime. Un `spawn_blocking` ya iniciado no se aborta, y soltar el runtime lo espera (verificado: 500 ms de espera); para acotarlo, `Runtime::shutdown_timeout`.
6. Cerrar recursos: pool de BD, flush de logs.

La cancelación es cooperativa: sin plazo de drenado, una tarea atascada cuelga el despliegue.

## Tiempo y pruebas

- `interval` dispara de inmediato la primera vez y su `MissedTickBehavior` por defecto es `Burst`: elige `Delay` o `Skip` si un tick tardío no debe recuperarse a ráfagas.
- `#[tokio::test(start_paused = true)]` exige la feature `test-util` (sin ella no compila) y avanza un reloj virtual: probar un timeout de una hora tarda microsegundos.
