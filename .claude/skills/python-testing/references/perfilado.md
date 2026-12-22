# Perfilado y diagnóstico

Verificado en diciembre de 2026 con Python 3.15.0 y 3.14.11. Los flags de Tachyon se comprobaron con `--help` de 3.15.0. Confirma la versión actual.

Mide antes de optimizar: optimizar sin datos complica el código en el lugar equivocado.

## `profiling.sampling` (Tachyon, ≥3.15, PEP 799)

Lee la pila del proceso objetivo a 1 kHz por defecto (<1 % de sobrecarga). Subcomandos: `run`, `attach <PID>`, `dump <PID>` (volcado instantáneo de pila) y `replay` (convierte perfiles `--binary` comprimidos con `zstd` a otros formatos).

| Opción | Efecto |
|---|---|
| `--mode {wall,cpu,gil,exception}` | E/S y esperas, cómputo puro, contención del GIL o excepciones |
| `--async-aware` con `--async-mode {running,all}` | Árbol de Tasks async; incompatible con `--mode` |
| `--live` | TUI interactiva estilo `top` |
| `-a`, `--all-threads` | Todos los hilos, no solo el principal |
| `--native` | Marcos `<native>` de C o Rust |
| `--opcodes` | Perfil por instrucción de bytecode y sus especializaciones |
| `--subprocesses` | Incluye procesos hijos |
| `--flamegraph -o report.html` | HTML interactivo (`--flamegraph` no recibe nombre de archivo) |
| `--diff-flamegraph base.bin -o diff.html` | Regresión frente a una línea base `--binary` |
| `--heatmap`, `--gecko`, `--jsonl` | Mapa de calor por línea (en `run`, `attach` y `replay`), Firefox Profiler, JSONL |

```text
python -m profiling.sampling attach <PID> -d 30 -a --flamegraph -o report.html
python -m profiling.sampling attach <PID> --async-aware --async-mode all --live
python -m profiling.sampling run --binary -o base.bin app.py
python -m profiling.sampling run --diff-flamegraph base.bin -o diff.html app.py
```

## Otros perfiladores

- `profiling.tracing` (alias `cProfile`) instrumenta cada llamada: distorsiona funciones pequeñas y frecuentes y no es apto para producción. El módulo `profile` en Python puro está deprecado (eliminación prevista en 3.17).
- Frame pointers por defecto (≥3.15, PEP 831): `perf`, eBPF y `py-spy` desenrollan pilas mixtas Python + C o Rust sin símbolos DWARF. En 3.14, `py-spy` o `scalene` cubren el muestreo en producción.
- `python -X importtime=2` (≥3.14): `self [us]` y `cumulative [us]` por import, con `cached` para los ya cargados. Es la medición que justifica un import local o un `lazy import`.

## Memoria

- `tracemalloc` (stdlib): `take_snapshot()` y `after.compare_to(before, "lineno")` localizan fugas de objetos Python con precisión de línea. No ve el `malloc` de extensiones.
- `memray`: rastrea asignaciones Python y nativas (`malloc`, `mmap`) y genera flamegraphs de pico y de memoria retenida.
- Ciclos de referencia: si `tracemalloc` muestra crecimiento sostenido tras `gc.collect()`, inspecciona con `gc.get_referrers()` o `gc.set_debug(gc.DEBUG_SAVEALL)`.

## Lag del event loop

En servicios `asyncio`, una tarea de latido duerme `interval` (p. ej. 100 ms) y mide `max(0.0, loop.time() - expected)`. Picos sostenidos de 20 a 50 ms delatan trabajo CPU-bound o E/S síncrona bloqueando el bucle. Ejemplo en [ejemplos.md](ejemplos.md).

## Depuración remota

- `python -m pdb -p <PID>` (≥3.14, PEP 768): interfaz segura, sin coste en reposo; pausa el hilo objetivo en el siguiente límite seguro de bytecode, sin el riesgo de corrupción de adjuntar `gdb` a mano.
- `python -m asyncio pstree <PID>` muestra el árbol de Tasks de un proceso colgado.
- En contenedores, añade `PYTHONFAULTHANDLER=1` para obtener la pila ante `SIGSEGV`, `SIGABRT` o `SIGUSR1`.
