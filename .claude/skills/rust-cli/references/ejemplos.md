# Ejemplos verificados

Todo compilado en edición 2024 con Rust estable 1.100.1: `cargo clippy --all-targets -- -D warnings` limpio y `cargo test` en verde. El script de un solo archivo se ejecutó con `cargo +nightly` 1.103.0-nightly (18 de diciembre de 2026). Verificado en diciembre de 2026; confirma las versiones actuales de `clap` y `serde_json` antes de copiar.

## Crate completo: CLI con hook `PreToolUse`

`Cargo.toml` (dependencias: `clap` 4 con `derive`, `serde` con `derive`, `serde_json`). `evaluate` es ilustrativo: una búsqueda de subcadenas no es una guardia de seguridad real. Probado: un `deny` sale con exit 0 y el JSON en stdout; una entrada ilegible, o que no es un objeto JSON (`[]`), sale con 2 y el motivo en stderr; un campo nuevo como `session_id` no rompe.

```rust
use std::io::{self, Read, Write};
use std::process::ExitCode;

use clap::{Parser, Subcommand, ValueEnum};
use serde::{Deserialize, Serialize};

#[derive(Parser, Debug)]
#[command(version, about = "Command guard for agent hooks")]
struct Cli {
    /// Format of the data `check` writes to stdout (`hook` always emits the protocol JSON).
    #[arg(long, value_enum, default_value_t = Format::Json, global = true)]
    format: Format,
    #[command(subcommand)]
    command: Command,
}

#[derive(Clone, Copy, Debug, ValueEnum)]
enum Format {
    Json,
    Text,
}

#[derive(Subcommand, Debug)]
enum Command {
    /// Read the hook JSON from stdin and decide allow/deny.
    Hook,
    /// Evaluate a single command (to try the rules).
    Check { command: String },
}

// Tolerant input: no deny_unknown_fields, Option/default for what may be missing.
#[derive(Debug, Deserialize)]
struct HookInput {
    #[serde(default)]
    tool_name: String,
    #[serde(default)]
    tool_input: ToolInput,
}

#[derive(Debug, Default, Deserialize)]
struct ToolInput {
    command: Option<String>,
}

#[derive(Debug, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
struct HookOutput {
    hook_specific_output: Decision,
}

#[derive(Debug, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
struct Decision {
    hook_event_name: &'static str,
    permission_decision: &'static str,
    permission_decision_reason: String,
}

// Illustrative rules only: a substring match is NOT a real security guard
// (it misses `rm  -rf /`, quoting, aliases, etc.). Use it to show the shape.
fn evaluate(command: &str) -> Result<(), String> {
    const FORBIDDEN: [&str; 2] = ["rm -rf /", "git push --force"];
    FORBIDDEN
        .iter()
        .find(|p| command.contains(**p))
        .map_or(Ok(()), |p| Err(format!("forbidden pattern: {p}")))
}

// Pure logic: touches neither stdin, stdout nor the process.
fn decide(input: &HookInput) -> Option<HookOutput> {
    if input.tool_name != "Bash" {
        return None;
    }
    let cmd = input.tool_input.command.as_deref()?;
    evaluate(cmd).err().map(|reason| HookOutput {
        hook_specific_output: Decision {
            hook_event_name: "PreToolUse",
            permission_decision: "deny",
            permission_decision_reason: reason,
        },
    })
}

fn run(cli: &Cli) -> Result<ExitCode, Box<dyn std::error::Error>> {
    let mut stdout = io::stdout().lock();
    match &cli.command {
        Command::Hook => {
            let mut buf = String::new();
            io::stdin().lock().read_to_string(&mut buf)?;
            let value: serde_json::Value = serde_json::from_str(&buf)?;
            if !value.is_object() {
                return Err("hook input must be a JSON object".into());
            }
            let input: HookInput = serde_json::from_value(value)?;
            if let Some(output) = decide(&input) {
                serde_json::to_writer(&mut stdout, &output)?;
                writeln!(stdout)?;
            }
            Ok(ExitCode::SUCCESS)
        }
        Command::Check { command } => match evaluate(command) {
            Ok(()) => {
                match cli.format {
                    Format::Json => writeln!(stdout, "{{\"allowed\":true}}")?,
                    Format::Text => writeln!(stdout, "allowed")?,
                }
                Ok(ExitCode::SUCCESS)
            }
            Err(reason) => {
                eprintln!("denied: {reason}");
                Ok(ExitCode::from(1))
            }
        },
    }
}

fn main() -> ExitCode {
    let cli = Cli::parse();
    match run(&cli) {
        Ok(code) => code,
        Err(e) => {
            eprintln!("error: {e}");
            // Security guard: fail closed. In a Claude Code hook only 2 blocks.
            ExitCode::from(2)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn input(json: &str) -> HookInput {
        serde_json::from_str(json).expect("valid json")
    }

    #[test]
    fn denies_dangerous_command() {
        let i = input(r#"{"tool_name":"Bash","tool_input":{"command":"git push --force origin main"},"extra":1}"#);
        let o = decide(&i).expect("must deny");
        assert_eq!(o.hook_specific_output.permission_decision, "deny");
    }

    #[test]
    fn ignores_other_tools_and_missing_fields() {
        assert!(decide(&input(r#"{"tool_name":"Read"}"#)).is_none());
        assert!(decide(&input("{}")).is_none());
    }

    #[test]
    fn rejects_non_object_input() {
        let value: serde_json::Value = serde_json::from_str("[]").unwrap();
        assert!(!value.is_object());
    }

    #[test]
    fn cli_validates_definition() {
        use clap::CommandFactory;
        Cli::command().debug_assert();
    }
}
```

## Contrastes

### ❌ `println!` ante stdout cerrado, ✅ `writeln!` con `BrokenPipe`

Con `| head -1`, el ❌ muere con `panicked … failed printing to stdout: Broken pipe` y estado 101; el ✅ sale con 0.

```rust
// ❌ bad_pipe.rs
fn main() {
    for i in 0..100_000 {
        println!("{i}"); // panics when stdout is closed
    }
}

// ✅ good_pipe.rs
use std::io::{self, ErrorKind, Write};
use std::process::ExitCode;

fn emit() -> io::Result<()> {
    let mut out = io::stdout().lock();
    for i in 0..100_000 {
        writeln!(out, "{i}")?;
    }
    out.flush()
}

fn main() -> ExitCode {
    match emit() {
        Ok(()) => ExitCode::SUCCESS,
        Err(e) if e.kind() == ErrorKind::BrokenPipe => ExitCode::SUCCESS,
        Err(e) => {
            eprintln!("error: {e}");
            ExitCode::FAILURE
        }
    }
}
```

### ❌ `process::exit` en medio de la lógica, ✅ `ExitCode` desde `main`

El ❌ sale con 1 **sin** imprimir `cleanup ran`; el ✅ sale con 1 y sí lo imprime.

```rust
use std::process::ExitCode;

struct Guard;
impl Drop for Guard {
    fn drop(&mut self) {
        eprintln!("cleanup ran");
    }
}

fn bad() {
    let _g = Guard;
    std::process::exit(1); // Drop never runs
}

fn good() -> ExitCode {
    let _g = Guard;
    ExitCode::from(1) // Drop runs on return
}

fn main() -> ExitCode {
    if std::env::args().nth(1).as_deref() == Some("bad") {
        bad();
    }
    good()
}
```

### ❌ `deny_unknown_fields` en el protocolo de otro programa

El test pasa: el struct estricto falla ante `session_id` (en un hook que sale con 2, eso bloquea todo) y el tolerante no.

```rust
    use serde::Deserialize;

    #[derive(Deserialize)]
    #[serde(deny_unknown_fields)]
    struct Strict {
        #[allow(dead_code)]
        tool_name: String,
    }

    #[derive(Deserialize)]
    struct Tolerant {
        tool_name: String,
    }

    #[test]
    fn strict_breaks_on_new_field() {
        let json = r#"{"tool_name":"Bash","session_id":"abc"}"#;
        assert!(serde_json::from_str::<Strict>(json).is_err());
        assert_eq!(serde_json::from_str::<Tolerant>(json).unwrap().tool_name, "Bash");
    }
```

### Guardia que falla abierta, ✅ cerrada

| ❌ Abierta | ✅ Cerrada |
|---|---|
| `Err(e) => { eprintln!("{e}"); ExitCode::from(1) }`: 1 no bloquea, la acción pasa | `Err(e) => { eprintln!("error: {e}"); ExitCode::from(2) }`: bloquea con el motivo en stderr |

## Script de un archivo `[nightly]`

Ejecutado con `chmod +x count.rs && echo '{"a":1,"b":2}' | ./count.rs --field a` (imprime `1`) y con `cargo +nightly -Zscript count.rs`. Clippy: `CARGO_UNSTABLE_SCRIPT=true cargo +nightly clippy --manifest-path count.rs -- -D warnings`, limpio. En estable, `cargo count.rs` falla con «requires `-Zscript`» y `rustc` con `E0658: frontmatters are experimental`.

```rust
#!/usr/bin/env -S cargo +nightly -Zscript
---cargo
[package]
edition = "2024"

[dependencies]
clap = { version = "=4.6.10", features = ["derive"] }
serde_json = "=1.0.149"
---

// Count top-level keys of the JSON on stdin, or print one field.
use std::io::Read;
use std::process::ExitCode;

use clap::Parser;

#[derive(Parser)]
struct Args {
    /// Field to extract (if omitted, count the keys).
    #[arg(long)]
    field: Option<String>,
}

fn main() -> ExitCode {
    let args = Args::parse();
    let mut buf = String::new();
    if let Err(e) = std::io::stdin().read_to_string(&mut buf) {
        eprintln!("error reading stdin: {e}");
        return ExitCode::from(2);
    }
    let v: serde_json::Value = match serde_json::from_str(&buf) {
        Ok(v) => v,
        Err(e) => {
            eprintln!("invalid JSON: {e}");
            return ExitCode::from(2);
        }
    };
    match (&args.field, v.as_object()) {
        (Some(c), Some(o)) => match o.get(c) {
            Some(x) => println!("{x}"),
            None => return ExitCode::from(1),
        },
        (None, Some(o)) => println!("{}", o.len()),
        (_, None) => return ExitCode::from(2),
    }
    ExitCode::SUCCESS
}
```
