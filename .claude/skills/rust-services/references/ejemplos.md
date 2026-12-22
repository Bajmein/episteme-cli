# Ejemplos verificados

Compilados con edición 2024 y `cargo clippy --all-targets -- -D warnings` (axum 0.8.9, sqlx 0.9.1, reqwest 0.13.5, tower-http 0.6, tracing 0.1; verificado en diciembre de 2026: confirma las versiones actuales). Dependencias usadas: `axum` (feature `macros`), `tower-http` (`trace`, `timeout`, `limit`, `catch-panic`), `tower` (`limit`), `sqlx` (`runtime-tokio`, `sqlite`), `reqwest` (`json`), `tracing`, `tracing-subscriber` (`env-filter`, `json`), `tracing-appender`, `tokio` (`full`), `serde`, `serde_json`, `thiserror`, `anyhow`.

## Servicio con las capas de producción

Ruta con llaves, estado, error único, capas en orden, apagado ordenado y cliente reqwest de prueba.

```rust
// file: servicio
use std::time::Duration;

use axum::extract::{Path, State};
use axum::http::StatusCode;
use axum::response::{IntoResponse, Response};
use axum::routing::{get, post};
use axum::{Json, Router};
use serde::{Deserialize, Serialize};
use sqlx::sqlite::SqlitePoolOptions;
use sqlx::{FromRow, SqlitePool};
use tokio::net::TcpListener;
use tower::limit::ConcurrencyLimitLayer;
use tower_http::catch_panic::CatchPanicLayer;
use tower_http::limit::RequestBodyLimitLayer;
use tower_http::timeout::TimeoutLayer;
use tower_http::trace::TraceLayer;
use tracing::{info, instrument};

#[derive(Clone)]
struct AppState {
    db: SqlitePool, // el pool ya es Arc por dentro: clonarlo es barato
}

#[derive(Debug, Serialize, Deserialize, FromRow)]
struct Note {
    id: i64,
    text: String,
}

#[derive(Debug, Deserialize)]
struct NewNote {
    text: String,
}

#[derive(Debug, thiserror::Error)]
enum ApiError {
    #[error("not found")]
    NotFound,
    #[error("database error")]
    Db(#[from] sqlx::Error),
}

impl IntoResponse for ApiError {
    fn into_response(self) -> Response {
        let status = match &self {
            ApiError::NotFound => StatusCode::NOT_FOUND,
            ApiError::Db(e) => {
                tracing::error!(error = %e, "database failure"); // el detalle al log, no al cliente
                StatusCode::INTERNAL_SERVER_ERROR
            }
        };
        (status, self.to_string()).into_response()
    }
}

// skip_all: `input` lleva el texto del usuario (posible PII) y no debe ir al span.
#[instrument(skip_all)]
async fn create(State(state): State<AppState>, Json(input): Json<NewNote>) -> Result<(StatusCode, Json<Note>), ApiError> {
    let note = sqlx::query_as::<_, Note>("INSERT INTO notes (text) VALUES (?1) RETURNING id, text")
        .bind(input.text)
        .fetch_one(&state.db)
        .await?;
    Ok((StatusCode::CREATED, Json(note)))
}

#[instrument(skip_all, fields(id))]
async fn read(State(state): State<AppState>, Path(id): Path<i64>) -> Result<Json<Note>, ApiError> {
    tracing::Span::current().record("id", id); // campo explícito, solo lo permitido
    sqlx::query_as::<_, Note>("SELECT id, text FROM notes WHERE id = ?1")
        .bind(id)
        .fetch_optional(&state.db)
        .await?
        .map(Json)
        .ok_or(ApiError::NotFound)
}

fn router(state: AppState) -> Router {
    Router::new()
        .route("/health", get(|| async { "ok" }))
        .route("/notes", post(create))
        .route("/notes/{id}", get(read)) // axum 0.8: {id}, no :id
        // Cada .layer envuelve a las anteriores: la última es la más externa.
        .layer(RequestBodyLimitLayer::new(64 * 1024))
        .layer(ConcurrencyLimitLayer::new(256))
        .layer(CatchPanicLayer::new())
        .layer(TimeoutLayer::with_status_code(StatusCode::REQUEST_TIMEOUT, Duration::from_secs(10)))
        .layer(TraceLayer::new_for_http()) // la más externa: registra también los 408 y los 500
        .with_state(state)
}

async fn shutdown_signal() {
    let ctrl_c = async { tokio::signal::ctrl_c().await.expect("Ctrl+C handler") };
    #[cfg(unix)]
    let term = async {
        tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
            .expect("SIGTERM handler")
            .recv()
            .await;
    };
    #[cfg(not(unix))]
    let term = std::future::pending::<()>();
    tokio::select! { () = ctrl_c => {}, () = term => {} }
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    tracing_subscriber::fmt()
        .with_env_filter(tracing_subscriber::EnvFilter::try_from_default_env().unwrap_or_else(|_| "info".into()))
        .with_writer(std::io::stderr)
        .init();

    // ":memory:" es una BD distinta por conexión: una sola.
    let db = SqlitePoolOptions::new().max_connections(1).connect("sqlite::memory:").await?;
    sqlx::query("CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL)").execute(&db).await?;

    let listener = TcpListener::bind("127.0.0.1:0").await?;
    let addr = listener.local_addr()?;
    info!(%addr, "listening");

    let (tx, rx) = tokio::sync::oneshot::channel::<()>();
    let server = tokio::spawn(async move {
        axum::serve(listener, router(AppState { db: db.clone() }))
            .with_graceful_shutdown(async move {
                tokio::select! { _ = rx => {}, () = shutdown_signal() => {} }
            })
            .await?;
        db.close().await; // tras drenar las peticiones en vuelo
        std::io::Result::Ok(())
    });

    // Un solo Client, con timeouts explícitos.
    let client = reqwest::Client::builder()
        .timeout(Duration::from_secs(5))
        .connect_timeout(Duration::from_secs(2))
        .build()?;
    let created: Note = client
        .post(format!("http://{addr}/notes"))
        .json(&serde_json::json!({ "text": "hello" }))
        .send()
        .await?
        .error_for_status()? // sin esto, un 4xx/5xx es Ok
        .json()
        .await?;
    let read: Note = client.get(format!("http://{addr}/notes/{}", created.id)).send().await?.error_for_status()?.json().await?;
    assert_eq!(read.text, "hello");
    assert_eq!(client.get(format!("http://{addr}/notes/999")).send().await?.status(), StatusCode::NOT_FOUND);
    // Cuerpo por encima del límite: 413 antes de llegar al handler.
    let big = client.post(format!("http://{addr}/notes")).json(&serde_json::json!({ "text": "x".repeat(70_000) })).send().await?;
    assert_eq!(big.status(), StatusCode::PAYLOAD_TOO_LARGE);

    let _ = tx.send(());
    server.await??;
    println!("ok");
    Ok(())
}
```

## sqlx 0.9: SQL dinámico

```rust
// file: sqlsafe
use sqlx::sqlite::SqlitePoolOptions;
use sqlx::{QueryBuilder, Sqlite, SqlitePool};

// Por defecto: literal + bind.
async fn by_id(pool: &SqlitePool, id: i64) -> Result<Option<String>, sqlx::Error> {
    sqlx::query_scalar::<_, String>("SELECT text FROM notes WHERE id = ?1").bind(id).fetch_optional(pool).await
}

// Filtros opcionales: QueryBuilder (cada valor va por push_bind).
async fn search(pool: &SqlitePool, needle: Option<&str>, min_id: Option<i64>) -> Result<Vec<String>, sqlx::Error> {
    let mut qb = QueryBuilder::<Sqlite>::new("SELECT text FROM notes WHERE 1 = 1");
    if let Some(n) = needle {
        qb.push(" AND text LIKE ").push_bind(format!("%{n}%"));
    }
    if let Some(m) = min_id {
        qb.push(" AND id >= ").push_bind(m);
    }
    qb.build_query_scalar::<String>().fetch_all(pool).await
}

// Un nombre de tabla no se enlaza: lista cerrada y AssertSqlSafe.
async fn count(pool: &SqlitePool, table: &str) -> Result<i64, sqlx::Error> {
    assert!(["notes", "tags"].contains(&table));
    let sql = format!("SELECT COUNT(*) FROM {table}");
    sqlx::query_scalar::<_, i64>(sqlx::AssertSqlSafe(sql)).fetch_one(pool).await
}

#[tokio::main]
async fn main() -> Result<(), sqlx::Error> {
    let pool = SqlitePoolOptions::new().max_connections(1).connect("sqlite::memory:").await?;
    sqlx::query("CREATE TABLE notes (id INTEGER PRIMARY KEY, text TEXT NOT NULL)").execute(&pool).await?;
    sqlx::query("INSERT INTO notes (text) VALUES ('alpha'), ('beta')").execute(&pool).await?;
    assert_eq!(by_id(&pool, 1).await?.as_deref(), Some("alpha"));
    assert_eq!(search(&pool, Some("bet"), None).await?, ["beta"]);
    assert_eq!(search(&pool, None, Some(1)).await?.len(), 2);
    assert_eq!(count(&pool, "notes").await?, 2);
    Ok(())
}
```

```rust
// file: sqlinjection_fail  (EXPECT-FAIL: E0277)
// ❌ Un String armado con format! no compila en sqlx 0.9:
// error[E0277]: dynamic SQL strings should be audited for possible injections
use sqlx::SqlitePool;

async fn by_text(pool: &SqlitePool, text: &str) -> Result<i64, sqlx::Error> {
    let sql = format!("SELECT COUNT(*) FROM notes WHERE text = '{text}'");
    sqlx::query_scalar::<_, i64>(sql).fetch_one(pool).await
}

fn main() {}
```

## reqwest: contraste

```rust
// file: reqwest_contrast
use std::time::Duration;

// ❌ Cliente nuevo por llamada, sin timeouts, y un 500 es Ok.
async fn bad(url: &str) -> reqwest::Result<String> {
    reqwest::get(url).await?.text().await
}

// ✅ Client compartido, timeouts, error_for_status.
struct Api {
    client: reqwest::Client, // clonar el Client es barato; se crea una vez
}

impl Api {
    fn new() -> reqwest::Result<Self> {
        let client = reqwest::Client::builder()
            .timeout(Duration::from_secs(5))
            .connect_timeout(Duration::from_secs(2))
            .build()?;
        Ok(Self { client })
    }

    async fn get(&self, url: &str) -> reqwest::Result<String> {
        self.client.get(url).send().await?.error_for_status()?.text().await
    }
}

fn main() {
    let _ = (bad, Api::new, Api::get);
}
```

## tracing

```rust
// file: tracing_example
use std::fmt;

use tracing::{Instrument, info, info_span, instrument};
// Dentro de otro span, `.in_current_span()` hace lo mismo sin nombrarlo.

// Newtype con Debug redactado: el secreto no llega al log ni por error.
struct Token(#[allow(dead_code)] String);

impl fmt::Debug for Token {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("Token(***)")
    }
}

// skip_all + campos explícitos; err registra el Err como evento.
#[instrument(skip_all, fields(user_id), err)]
async fn login(user_id: u64, _token: Token) -> Result<(), std::io::Error> {
    info!(user_id, "login");
    Ok(())
}

#[tokio::main]
async fn main() -> anyhow::Result<()> {
    // Escritura sin bloquear (aquí a stderr; con un fichero es igual): el guard vive hasta el final de main.
    let (writer, _guard) = tracing_appender::non_blocking(std::io::stderr());
    // try_init: no hace panic si ya hay un suscriptor (tests).
    let _ = tracing_subscriber::fmt()
        .with_env_filter(tracing_subscriber::EnvFilter::new("info,sqlx=warn"))
        .with_writer(writer)
        .try_init();

    login(7, Token("s3cret".into())).await?;

    // ❌ tokio::spawn(async { info!("sin span del padre") }) pierde el span actual.
    // ✅ El span cruza el spawn solo si se pasa.
    let span = info_span!("job", id = 1);
    tokio::spawn(async { info!("dentro de job") }.instrument(span)).await?;
    Ok(())
}
```

## Trabajo bloqueante en un handler

```rust
// file: blocking
use axum::Router;
use axum::http::StatusCode;
use axum::routing::get;

// ❌ std::thread::sleep o std::fs dentro de un handler congela un worker del runtime.
// ✅ spawn_blocking (y comprobar el JoinError).
async fn hash() -> Result<String, StatusCode> {
    tokio::task::spawn_blocking(|| {
        std::thread::sleep(std::time::Duration::from_millis(5)); // cómputo o fs bloqueante
        "done".to_string()
    })
    .await
    .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)
}

fn main() {
    let _app: Router = Router::new().route("/hash", get(hash));
}
```
