# Contrato de una CLI que consume un agente o un script

Verificado en diciembre de 2026 con `clap` 4.6.10 y Rust 1.100.1. Confirma la versión actual en crates.io.

## stdout, stderr y códigos de salida

1. **stdout = datos** (JSON o líneas parseables); **stderr = diagnósticos** (logs, progreso, errores). Mezclarlos rompe el parseo del consumidor.
2. **Códigos documentados**: `0` éxito; `1` fallo de la operación; `2` uso incorrecto. `clap` ya sale con 2 ante un error de argumentos y con 0 ante `--help` y `--version`: no los reimplementes.
3. **`main` devuelve `ExitCode`.** `std::process::exit` no ejecuta `Drop` de los locales (buffers, ficheros temporales, guards). Usa `?` hasta el borde y convierte el error en un código solo en `main`.
4. **Sin interactividad si no hay TTY**: comprueba `std::io::IsTerminal` (≥1.70) antes de preguntar nada; sin prompts bloqueantes.
5. **Salida estable**: un modo `--format json` con esquema documentado. Cambiar el esquema es cambiar la API pública.
6. **Vacía antes de salir**: `stdout().lock()` y `flush()` explícito, y propaga su error.
7. **Tubería rota**: Rust ignora `SIGPIPE`, así que `println!` hace panic (estado 101) cuando stdout se cierra (`| head`). En CLIs que emiten mucho, usa `writeln!` sobre el lock y trata `ErrorKind::BrokenPipe` como salida limpia (ejemplo en `ejemplos.md`).

## Errores a stderr

Con `anyhow`, imprime la cadena completa de causas con el formato alternativo: `eprintln!("error: {err:#}")`. Con tipos propios, `Display` en una línea y los detalles en `-v`/logs. Los logs de una CLI van a stderr (`tracing_subscriber` con `with_writer(std::io::stderr)`); nunca a stdout.

## `clap` 4 (derive)

- `#[derive(Parser)]` en la struct raíz, `#[derive(Subcommand)]` en un enum, `#[derive(ValueEnum)]` para opciones cerradas, `global = true` para flags compartidos entre subcomandos.
- Prefiere `PathBuf` para rutas (no `String`) y `ValueEnum` en vez de strings libres.
- `#[command(version, about)]` toma versión y descripción de `Cargo.toml`.
- **Siempre** un test con `Cli::command().debug_assert()` (`use clap::CommandFactory`): valida la definición en CI (flags duplicados, `global` mal puesto, valores por defecto inválidos) sin ejecutar el binario.
- `Cli::parse()` termina el proceso ante un error de uso. En tests y en lógica reutilizable usa `Cli::try_parse_from([...])` y devuelve el `clap::Error`.
- Autocompletado con `clap_complete`; tests de extremo a extremo con `assert_cmd` (sin ejecutar en esta verificación).
- Para binarios mínimos sin ayuda ni validación, `argh` o `lexopt`; por defecto, `clap`.
