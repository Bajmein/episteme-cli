---
name: rust-services
description: "Servicios en Rust: handlers, rutas y capas de axum 0.8, tower-http, reqwest (Client, timeouts), sqlx (bind, pool, SqlSafeStr, E0277) y tracing (instrument, spans, EnvFilter). Úsala al escribir o revisar un servidor o cliente HTTP, SQL o logs. No cubre tokio puro (rust-async) ni errores (rust-errors-unsafe)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---
# rust-services

Servicios HTTP y de datos en Rust: axum 0.8 con tower y tower-http, clientes reqwest 0.13, SQL con sqlx 0.9 y observabilidad con tracing.
Versiones, orden de capas, apagado y detalle de cada crate en `references/stack.md`.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-34** (la regla vale siempre; sqlx 0.9 la impone en compilación): datos externos en SQL → `.bind()` (o `query!`/`query_as!`); nunca `format!` ni concatenación → impide la inyección SQL. En sqlx 0.9 un `String` dinámico ni compila (`E0277: dynamic SQL strings should be audited`); no lo «arregles» con `AssertSqlSafe` sin validar.

Reglas derivadas de la prosa (sin ID):

- Rutas axum 0.8 → `/notas/{id}`; la sintaxis `:id` de 0.7 ya no vale.
- Handler con extractor de cuerpo (`Json`, `String`, `Bytes`) → uno solo y el último argumento.
- Errores de dominio → un único `impl IntoResponse for ApiError` que traduce a `StatusCode`; el detalle va al log (`tracing::error!`), nunca al cliente.
- Estado compartido → `State<T>` con `T: Clone` barato (`Pool`, `Arc<Config>`).
- Servidor de producción → `TimeoutLayer`, límite de cuerpo (`DefaultBodyLimit` o `RequestBodyLimitLayer`), `ConcurrencyLimitLayer`, `CatchPanicLayer`, `with_graceful_shutdown` con Ctrl+C y SIGTERM, y `/health`.
- Cliente HTTP → un solo `reqwest::Client` reutilizado, con `timeout` y `connect_timeout`, y `error_for_status()` en cada respuesta.
- Reintentos → solo en métodos idempotentes, con backoff y jitter.
- Trabajo bloqueante en un handler → I/O bloqueante (`std::fs`, `thread::sleep`) a `spawn_blocking`; CPU sostenido a rayon con `oneshot`; nunca `reqwest::blocking`.
- `#[instrument]` en handlers → `skip_all` y campos explícitos (`skip(state)` deja pasar el cuerpo `Json`, con PII); `err` registra el `Err`.
- Logs → campos estructurados (`info!(%addr, user_id, "login")`), no `format!` en el mensaje; nunca secretos ni PII.
- Spans a través de `tokio::spawn` → `.instrument(span)` o `.in_current_span()`.
- Pruebas de rutas → el `Router` es un `Service`: `tower::ServiceExt::oneshot` sin abrir un puerto (feature `util` de tower); cubre el orden de capas.
- Filtros de logs → `EnvFilter` y `RUST_LOG` (`info,sqlx=warn,mi_app=debug`); inicializa una sola vez al inicio de `main`.
- Pool sqlx → define `max_connections` y `acquire_timeout`; ciérralo con `pool.close().await` al apagar.
- Transacción → no la mantengas abierta durante una llamada HTTP externa.

## Decidir

| Escenario | Por defecto | Alternativa | Razón |
|---|---|---|---|
| Framework web | axum 0.8 | `actix-web`; hyper directo solo para proxies | Comparte tower, tokio y tracing |
| Cliente HTTP | `reqwest` con un `Client` | `hyper-util` directo | TLS, pool, JSON, redirecciones |
| BD async | `sqlx` (SQL explícito) | `diesel` (síncrono), `sea-orm` (ORM), `tokio-postgres` (solo Postgres) | Parametrizado, sin DSL |
| SQL con partes dinámicas (tabla, orden) | `QueryBuilder` con `push_bind`, o lista cerrada + `AssertSqlSafe` | nunca `format!` con datos del usuario | `SqlSafeStr` obliga a declarar la auditoría |
| `query!` o `query_as` + `FromRow` | `query_as` (sin BD en compilación) | `query!` si CI mantiene `DATABASE_URL` o `.sqlx/` | Decisión de proyecto: documenta cuál usas |
| Observabilidad | `tracing` + `tracing-subscriber` | `log` + `env_logger` (apps triviales) | Spans, campos estructurados, async |
| Destino de logs | JSON a stdout/stderr del orquestador en servicios; stderr en CLIs y hooks | fichero con `tracing-appender` `non_blocking` | stdout libre para datos |
| Reintentos HTTP | capa `tower` | `ClientBuilder::retry` de reqwest (sin backoff), `reqwest-middleware` (sin verificar) | Solo idempotentes, con backoff y jitter |
| Lock a través de `.await` | `tokio::sync::Mutex` | rediseñar con canal | El guard std no cruza un await |

## Gotchas

- **Orden de capas.** `.layer(A).layer(B)` pone B por fuera. `TraceLayer` la más externa (registra también los 408 del `TimeoutLayer`, que va justo debajo). Autenticación, CORS y timeouts cambian de semántica con el orden: test de integración.
- **Capas y rutas.** `Router::layer` envuelve las rutas añadidas antes de llamarla y también el fallback (404); `route_layer` aplica solo a las rutas que coinciden y hace panic si aún no hay rutas.
- **Límite de cuerpo.** Los extractores `Bytes`/`String`/`Json` limitan a 2 MB por defecto; `RequestBodyLimitLayer` responde 413 antes del handler.
- **`Handler` is not implemented.** Extractor no `Send`, argumento fuera de orden o guard retenido a través de `.await`. `#[axum::debug_handler]` (feature `macros`) mejora el mensaje.
- **`unwrap()` en un handler** mata la tarea de esa conexión: `CatchPanicLayer` o evitar panics.
- **Un 500 sin `error_for_status()` es `Ok`**; sin timeout, el `Client` cuelga indefinidamente; `reqwest::get(url)` en bucle crea un cliente por llamada.
- **reqwest ≥0.13:** TLS por defecto es `rustls` con el almacén del sistema; los métodos TLS de `ClientBuilder` llevan prefijo `tls_*`. OpenSSL es una feature explícita: revísala al subir desde 0.12.
- **sqlx:** `sqlite::memory:` es una BD por conexión (en tests, `max_connections(1)` o fichero temporal). Un pool agotado espera hasta `acquire_timeout`: causa típica de «se cuelga». `tx` soltada sin commit hace rollback. `query!` exige `DATABASE_URL` o `.sqlx/` versionado (`cargo sqlx prepare`).
- **tracing:** `.init()` hace panic si ya hay suscriptor (usa `try_init` en tests). El `WorkerGuard` de `non_blocking` debe vivir hasta el final de `main`. Los spans no cruzan `tokio::spawn` solos. `#[instrument]` sin `skip_all` registra todos los argumentos (secretos, PII).
- **Apagado.** Cierra el pool (`pool.close().await`) y suelta los guards de tracing después de que `serve` termine; así no cortas peticiones en vuelo.
- **Bloquear el runtime** (`std::thread::sleep`, `std::fs`, `reqwest::blocking`) congela un worker; con `current_thread`, todo el runtime.
- **OpenTelemetry y `tokio-console`** (`--cfg tokio_unstable`): versiones sin verificar.

## Checklist

Niveles: CRITICAL bloquea, WARNING se corrige, SUGGESTION es opcional.

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-SEC-05 | CRITICAL | `rg -inU 'format!\(\s*"\s*(select|insert|update|delete|with)\b' --glob '*.rs'` y revisión manual de concatenaciones | Consulta SQL construida con `format!` o concatenación de datos externos (R-34) |
| CR-CONC-06 | WARNING | revisión | `Client` de reqwest sin `timeout`/`connect_timeout`, creado por petición, o sin `error_for_status()` |
| CR-CONC-07 | WARNING | revisión | Servidor sin apagado ordenado, sin manejo de `SIGTERM`, sin `TimeoutLayer` o sin límite de cuerpo |
| CR-OBS-01 | WARNING | revisión | `#[instrument]` sin `skip`/`skip_all` sobre argumentos secretos o grandes |
| CR-OBS-02 | SUGGESTION | revisión | El `WorkerGuard` de `tracing-appender` no vive hasta el final de `main`; `.init()` llamado más de una vez |

Verificación general: `cargo clippy --all-targets -- -D warnings` limpio y `cargo test`.

## Referencias

- [references/stack.md](references/stack.md): versiones verificadas y detalle de axum, tower, reqwest, sqlx y tracing. Ábrelo al elegir versión, ordenar capas, configurar el pool o diseñar logs.
- [references/ejemplos.md](references/ejemplos.md): servicio completo con capas de producción, SQL dinámico con sqlx 0.9, contrastes ❌/✅ de reqwest, tracing y trabajo bloqueante. Ábrelo antes de escribir código nuevo.

## Skills hermanas

- `rust-async`: tokio, `select!`, cancel-safety, `JoinSet`, canales y apagado de tareas.
- `rust-errors-unsafe`: `Result`, `thiserror`, `anyhow` y panics.
- `rust-security-io`: secretos, `cargo-deny`, escritura atómica y `Command`.
- `rust-cli`: clap, stdout/stderr y hooks de agentes.
