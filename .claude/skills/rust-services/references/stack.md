# axum, tower, reqwest, sqlx y tracing: detalle

Versiones verificadas en diciembre de 2026 (confirma la actual antes de fijarlas): axum 0.8.9, axum-core 0.5.6, tower-http 0.6 (la que usa axum 0.8.9; existe la 0.7, que no es compatible con sus capas), reqwest 0.13.5, sqlx 0.9.1 (MSRV 1.94), tracing 0.1, tracing-subscriber 0.3.

## Pila HTTP

- `hyper` 1.x es el protocolo; `tower` define `Service`/`Layer`; `tower-http` trae capas listas (trazas, timeout, CORS, compresión, límite de cuerpo); axum las une. Usa hyper directo solo para proxies o servidores muy especializados. `actix-web` es una alternativa madura; en código nuevo, axum, porque comparte tower, tokio y tracing.
- Un `Router` es un `Service`: se puede probar sin red con `tower::ServiceExt::oneshot` (feature `util` de tower).
- Estado: `State<T>` + `.with_state(..)`, con `T: Clone` y barato (`Pool`, `Arc<Config>`).
- Extractores que consumen el cuerpo (`Json`, `String`, `Bytes`): solo uno por handler y el último.
- Límite de cuerpo: 2 MB por defecto en esos extractores (`DefaultBodyLimit`, 2 097 152 bytes). Ajusta con `DefaultBodyLimit` o con `RequestBodyLimitLayer` de tower-http (responde 413 antes del handler; verificado).
- Error `the trait Handler is not implemented`: extractor no `Send`, argumento fuera de orden o guard retenido a través de `.await`. `#[axum::debug_handler]` (feature `macros`) da un mensaje legible.
- Un `unwrap()` en un handler mata la tarea de esa conexión: `CatchPanicLayer` o no hacer panic.
- Falta típica en producción: timeout por petición, `ConcurrencyLimitLayer` o `load_shed`, límite de cuerpo, apagado ordenado, `/health`, CORS abierto por inercia.

### Orden de capas

`.layer(A).layer(B)` ejecuta B por fuera de A. Orden recomendado, de dentro a fuera: límite de cuerpo, concurrencia, `CatchPanicLayer`, `TimeoutLayer`, `TraceLayer` (la más externa registra también los 408 y los 500). Autenticación y CORS cambian de semántica según su posición: cúbrelo con un test de integración (ver `ejemplos.md`).

`Router::layer` envuelve las rutas ya añadidas y también el fallback (el 404); las rutas puestas después no la llevan. `route_layer` aplica la capa solo a las rutas que coinciden (no a los 404) y hace panic si el router aún no tiene rutas.

### Apagado ordenado

`axum::serve(listener, app).with_graceful_shutdown(fut)` deja terminar las peticiones en vuelo. `fut` escucha Ctrl+C y SIGTERM (el orquestador envía SIGTERM; en Windows solo existe Ctrl+C: `#[cfg(unix)]`). Tras `serve`, cierra el pool (`pool.close().await`) y suelta los guards de tracing. Para acotar el drenado no envuelvas `axum::serve` en `timeout` (mataría también el servicio sano): lanza `serve` con `tokio::spawn`, espera la señal y entonces `tokio::time::timeout(plazo, &mut handle)`. Si vence, llama a `handle.abort()`: soltar el `JoinHandle` no detiene la tarea y las peticiones lentas siguen vivas.

## reqwest 0.13

- Un `Client` por proceso (pool y TLS); clonarlo es barato. Configura `timeout` y `connect_timeout` siempre.
- `error_for_status()` convierte 4xx/5xx en `Err`. `.json(&T)` serializa y `.json::<T>()` deserializa (feature `json`).
- Reintentos solo en métodos idempotentes, con backoff y jitter (`ClientBuilder::retry` existe en 0.13.5 pero sin backoff; capa `tower` o `reqwest-middleware`, sin verificar).
- `reqwest::blocking` no se usa dentro de un runtime async.
- TLS: desde 0.13 el backend por defecto es `rustls` con `aws-lc` y `rustls-platform-verifier` (almacén de certificados del sistema). Los métodos de `ClientBuilder` para TLS llevan el prefijo `tls_*` (p. ej. `tls_certs_merge`). OpenSSL/native-tls es una feature explícita: revísala al actualizar desde 0.12.

## sqlx 0.9

- Consultas siempre parametrizadas: `.bind(x)`. Los placeholders son `?1` en SQLite y `$1` en Postgres.
- Barrera `SqlSafeStr`: `query`, `query_as` y `query_scalar` solo aceptan literales `&'static str`; un `String` da `E0277: dynamic SQL strings should be audited for possible injections` (comprobado con 0.9.1). Salidas, por orden: `.bind(..)`; `QueryBuilder` con `push_bind` para cláusulas condicionales; y solo tras validar contra una lista cerrada (tabla, columna, `ORDER BY`), `sqlx::AssertSqlSafe(sql)`. No «arregles» el error con `AssertSqlSafe` sin validar.
- `query_as::<_, T>(sql)` + `#[derive(FromRow)]` no necesita BD en compilación. `query!`/`query_as!` verifican el SQL contra `DATABASE_URL` o contra metadatos offline (`.sqlx/`, generado con `cargo sqlx prepare`, que se versiona; `cargo sqlx prepare --check` en CI, sin verificar). Más seguridad de tipos a cambio de ese flujo: decisión de proyecto, documenta cuál usas.
- `Pool`: define `max_connections` y `acquire_timeout`. Un pool agotado hace esperar a las consultas hasta el timeout: causa típica de «se cuelga el servicio».
- Transacciones: `let mut tx = pool.begin().await?; …; tx.commit().await?`. Soltar `tx` sin commit hace rollback. No mantengas una transacción abierta durante llamadas HTTP externas.
- Migraciones: `sqlx::migrate!()` sobre `./migrations`.
- `sqlite::memory:` crea una BD distinta por conexión: en tests, `max_connections(1)` o un fichero temporal.
- Alternativas: `diesel` (síncrono, DSL tipado), `sea-orm` (ORM), `tokio-postgres` (solo Postgres). Por defecto en servicios async, sqlx: SQL explícito y sin DSL.

## tracing

- Spans (intervalos con contexto) y eventos; `tracing-subscriber` decide dónde y cómo se emiten.
- `#[instrument(skip_all, fields(..), err)]`: un span por llamada con los argumentos como campos. `skip_all` y campos explícitos por defecto: `skip(state)` deja pasar el resto de argumentos (el cuerpo `Json` con PII). `skip` solo para excluir uno concreto. `err` registra el `Err` como evento.
- Campos estructurados: `info!(%addr, user_id, "login")`; `%` usa `Display`, `?` usa `Debug`. Sin `format!` en el mensaje cuando un campo basta.
- Filtros: `EnvFilter` y `RUST_LOG` (`RUST_LOG=info,sqlx=warn,mi_app=debug`).
- `.init()` hace panic si ya hay suscriptor global: inicializa una vez al inicio de `main`; `try_init` en tests.
- Salida: stderr en CLIs y hooks (stdout queda para datos); JSON (feature `json`) en servicios para que el orquestador lo recoja. A fichero sin bloquear: `tracing-appender` con `non_blocking`; conserva el `WorkerGuard` hasta el final de `main` (soltarlo antes pierde logs).
- Los spans se propagan por `.await` en la misma tarea, no a través de `tokio::spawn`: `.instrument(span)` o `.in_current_span()`.
- `TraceLayer` de tower-http abre un span por petición.
- OpenTelemetry (`tracing-opentelemetry`) y `tokio-console` (exige `--cfg tokio_unstable`): sin verificar.
- Nunca registres secretos ni PII: `skip`, o un newtype con `Debug` redactado.
