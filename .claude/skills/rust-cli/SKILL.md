---
name: rust-cli
description: "Escribir o revisar una CLI o un hook de agente en Rust: clap, stdout vs stderr, códigos de salida, ExitCode, tubería rota, hook PreToolUse que falla cerrado, serde tolerante, cargo script. No cubre errores ni unsafe (rust-errors-unsafe) ni tests (rust-testing)."
paths:
  - "**/*.rs"
  - "**/Cargo.toml"
---

# rust-cli

CLIs y hooks en Rust que consume un agente o un script: `clap` 4, contrato de stdout/stderr y códigos de salida, hooks `PreToolUse` de Claude Code con `serde_json`, scripts de un archivo.
Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-41** · CLI o hook que consume un agente → `stdout` solo datos, `stderr` diagnósticos; `main` devuelve `ExitCode` y el error va a stderr (con `anyhow`, `{err:#}`); nunca `process::exit` en medio de la lógica; en `clap`, exit 2 es uso incorrecto y no se reimplementa → `process::exit` no ejecuta `Drop`, y el parseo del agente exige un stdout limpio. Mínimo: `clap` 4 (derive); `IsTerminal` de std, ≥1.70.
- **R-42** · Guardia de seguridad en un hook `PreToolUse` → fallar cerrada ante cualquier error interno: exit 2 (motivo en stderr, bloquea) o exit 0 con el JSON `hookSpecificOutput` y `permissionDecision: "deny"`, sin mezclar las dos vías; deserializar el payload sin `deny_unknown_fields` y con `Option` o `#[serde(default)]` en lo que pueda faltar → solo el exit 2 o la decisión explícita bloquean: cualquier otro código (1, 3…) sin JSON válido deja pasar la acción (solo `onFailure: "block"` en la configuración del hook lo cubre), y `deny_unknown_fields` en un protocolo ajeno rompe ante un campo nuevo y bloquea todo. Mínimo: protocolo de hooks de Claude Code (`onFailure` exige Claude Code ≥2.1.295).

Esqueleto de `main` (compilado en `references/ejemplos.md`):

```rust
fn main() -> ExitCode {
    let cli = Cli::parse(); // clap sale con 2 ante un error de uso
    match run(&cli) {
        Ok(code) => code,
        Err(e) => {
            eprintln!("error: {e:#}"); // with anyhow; plain Display otherwise
            ExitCode::from(2) // guardia de hook: fallar cerrada
        }
    }
}
```

Para una CLI que no es guardia, el error de la operación sale con `1` y el de uso con `2`. Separa la decisión pura (`fn decide(&Input) -> Option<Output>`) de la E/S: se prueba sin lanzar procesos.

## Decidir

| Escenario | Por defecto | Alternativa | Razón |
|---|---|---|---|
| CLI | `clap` derive | `argh` o `lexopt` en binarios mínimos | ayuda, completado y validación |
| Salida de un hook | exit 0 + JSON, o exit 2 + stderr | no mezclar | protocolo del agente |
| Script de una vez en un repo | crate o `xtask` | cargo script `[nightly]`, `rust-script` | estable hoy |
| Pegamento efímero sin necesidad de tipos | shell o `uv run --script` | crate | menos coste |
| Logs de una CLI | `eprintln!` o `tracing` a stderr | `log` + `env_logger` (triviales) | stdout es de los datos |
| Error final en `main` | `ExitCode` desde `main`, `?` hasta el borde | `process::exit` solo al final de `main`, sin locales con `Drop` | `Drop` y buffers |
| Opciones cerradas | `ValueEnum` | `String` libre | validación y ayuda gratis |
| Rutas | `PathBuf` | `String` | no UTF-8 y semántica de ruta |
| Entrada del hook | structs tolerantes con `Option` | `serde_json::Value` si la forma varía | el agente añade campos |
| Datos emitidos | structs tipadas con `rename_all = "camelCase"` | `json!` en prototipos | esquema estable |

## Gotchas

- Rust ignora `SIGPIPE`: `println!` hace panic con `| head` (estado 101). En CLIs que emiten mucho: `writeln!` sobre `stdout().lock()` y `ErrorKind::BrokenPipe` como salida limpia.
- Un código de salida propio (3 = bloqueo) no sirve en un hook: solo 0, 2 y «otros». Una guardia que sale con 1 ante un error falla abierta.
- Exit 0 con stdout vacío no aprueba: sigue el flujo normal de permisos.
- Un campo nuevo del agente (`session_id`) rompe un struct con `deny_unknown_fields`; en un hook que sale con 2, bloquea todo. Estricto solo con lo que emites y con tu propia configuración.
- `Cli::parse()` termina el proceso: en tests y lógica reutilizable usa `try_parse_from`. Sin `Cli::command().debug_assert()` en un test, una definición inválida de `clap` se descubre en ejecución.
- Prompts o lectura de TTY sin comprobar `IsTerminal` cuelgan la CLI bajo un agente.
- Cambiar el esquema de `--format json` es cambiar la API: documenta y versiona.
- Un hook que emite JSON añade `\n` final y nada más en stdout: ni banners ni logs, aunque sean útiles.
- En un test de hook, cubre al menos: entrada válida peligrosa (deniega), otra herramienta (sin salida), JSON vacío `{}` (sin salida), basura (exit 2).
- Ante un error de lectura de stdin o de JSON, una CLI normal sale con 1 o 2 y un mensaje en stderr; la guardia de seguridad siempre con 2.
- `--help` y `--version` salen con 0 y escriben en stdout: no los interceptes para cambiar el código.
- Procesos hijos: `Command::new(prog).args([...])`, nunca `sh -c` con datos externos.
- cargo script es `[nightly]` (`-Zscript`): en estable, `cargo script.rs` y `rustc` fallan (`E0658`). No lo uses en CI estable ni en producción; con dependencias, versión exacta `=x.y.z`. No ejecutes un script descargado sin leerlo.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-CLI-01 | CRITICAL | revisión manual: cada `println!` y cada log; `cmd 2>/dev/null` debe dejar solo datos | Diagnósticos, banners o logs en `stdout` de una CLI o hook cuyo `stdout` es canal de datos o protocolo (hook, agente, `--json`). En una CLI cuyo `stdout` no es protocolo, baja a WARNING. |
| CR-CLI-02 | CRITICAL | prueba de hook con entrada inválida | Un hook de seguridad falla abierto: sale con 1, o con 0 sin decisión, ante un error interno. |
| CR-CLI-03 | WARNING | `Cli::command().debug_assert()` en un test | Falta ese test, o los structs de entrada de un hook o protocolo ajeno usan `deny_unknown_fields` (solo vale para configuración propia). |
| CR-CLI-04 | WARNING | revisión manual: buscar `process::exit` con `rg 'process::exit'` y los códigos en `--help` | CLI o hook con `process::exit` en medio de la lógica o con códigos de salida sin documentar; en una CLI normal, también diagnósticos en `stdout`. |

Qué hacer al revisar: lee primero `main` (¿`ExitCode`?, ¿qué código ante `Err`?), luego cada `println!` (¿datos o diagnóstico?) y por último los structs de `Deserialize`.

## Referencias

- [references/contrato-cli.md](references/contrato-cli.md): stdout/stderr, códigos, tubería rota, `clap`. Ábrelo al diseñar o revisar una CLI.
- [references/hooks-claude-code.md](references/hooks-claude-code.md): protocolo `PreToolUse`, vías de salida, `serde`. Ábrelo al escribir un hook.
- [references/cargo-script.md](references/cargo-script.md): estado `[nightly]`, uso y alternativas estables. Ábrelo ante un script de un archivo.
- [references/ejemplos.md](references/ejemplos.md): crate de hook completo, contrastes y script, todo compilado. Ábrelo para copiar código.

## Skills hermanas

- `rust-errors-unsafe`: `Result`, `thiserror`, panics, `unsafe`.
- `rust-security-io`: `Command`, escritura atómica, secretos.
- `rust-testing`: `assert_cmd`, nextest, clippy, CI.
- `rust-project`: módulos, features y publicación de binarios.
