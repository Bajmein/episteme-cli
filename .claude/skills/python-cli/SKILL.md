---
name: python-cli
description: "Scripts Python de un archivo (PEP 723, uv run --script), CLIs con argparse y hooks para agentes: stdout/stderr, exit codes, fail-closed, stdin, --dry-run, color. No cubre empaquetado ni pyproject (python-architecture), subprocess (python-errors-security) ni tests (python-testing)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
---

# python-cli

Scripts operativos de un solo archivo, CLIs y hooks que consume un agente (Claude Code, agy, Copilot CLI).
Cubre cabecera PEP 723, contrato de canales y códigos de salida, lectura de stdin y arranque en frío.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-39** CLI u hook consumido por agentes: reserva `stdout` para datos o protocolo (JSON o NDJSON) y manda todo diagnóstico, progreso, traza o aviso a `stderr`. Un hook de seguridad falla **cerrado** ante cualquier error interno (entrada ilegible, excepción, timeout) y tolera campos desconocidos en payloads ajenos (`extra="ignore"`). Motivo: un banner en `stdout` rompe el parseo, un fallo abierto deja pasar lo peligroso y un campo nuevo del protocolo no debe romper el hook. Todas las versiones.
- **R-40** Script operativo o de automatización de un solo archivo: cabecera PEP 723 (`# /// script`, `requires-python`, `dependencies`, `[tool.uv] exclude-newer`) y ejecución con `uv run --script`. Nunca dependas del Python ni de paquetes globales. Motivo: reproducibilidad hermética en cualquier máquina o agente sin contaminar entornos. Requiere uv ≥0.14.

Esqueleto mínimo de un hook sin dependencias. Lee stdin sin timeout: se cuelga si el emisor no cierra el pipe; para eso usa `read_stdin` de `references/ejemplos.md`, que trae también el ejemplo completo con Pydantic:

```python
# /// script
# requires-python = ">=3.14"
# dependencies = []
# [tool.uv]
# exclude-newer = "2026-12-01T00:00:00Z"
# ///
import json
import sys


def decide(payload: dict[str, object]) -> bool:
    return "secret" not in json.dumps(payload)


def main() -> int:
    raw = sys.stdin.read()
    payload = json.loads(raw)  # unknown fields are simply ignored
    allowed = decide(payload)
    sys.stdout.write(json.dumps({"allowed": allowed}) + "\n")
    return 0 if allowed else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as err:  # uncaught would exit 1 (fail-open)
        sys.stderr.write(f"internal error: {err!r}\n")
        sys.exit(2)
```

## Decidir

| Situación | Usa | Motivo |
|---|---|---|
| Utilidad de un archivo o hook de agente | Script PEP 723 + `uv run --script` + `exclude-newer` | Dependencias declarativas, cero polución global |
| Reproducibilidad exacta en CI y agentes | Además `uv lock --script <archivo>` (crea `<archivo>.lock`) | Resolución idéntica bit a bit |
| CLI simple o hook con 1-2 subcomandos | `argparse` | Sin dependencias, arranque rápido |
| CLI grande, muchos subcomandos o autocompletado | `typer` o `click` | Menos boilerplate; el contrato de canales sigue igual |
| Subcomando con import pesado | `lazy import` (≥3.15); en 3.14, import dentro del manejador | Arranque en frío; medir antes (`-X importtime`) |
| Entrada de un agente | Modelo tolerante: Pydantic `extra="ignore"` | Campos nuevos no rompen el hook |
| Salida hacia el agente | Esquema estricto y versionado | El consumidor depende de él |
| Lectura de stdin en hook multiplataforma | Hilo daemon + `queue.Queue.get(timeout=)` | `select` sobre stdin falla en Windows |

## Gotchas

- **Fallo abierto por defecto.** Una excepción no controlada sale con código 1, y en la mayoría de los hosts (Claude Code) 1 sin JSON válido es un error que no bloquea: la acción sigue. Envuelve `main()` en `try/except Exception` y sal con `2` desde un hook de seguridad. `SystemExit` se deja pasar.
- **Timeout de stdin también es entrada inválida.** Si el hilo lector no recibe nada en el plazo, un hook de seguridad bloquea; devolver «sin datos, permitido» es fallar abierto. Un hook que solo observa puede permitir, pero dilo en stderr.
- **Convención de salida (Claude Code).** `2` bloquea y `stderr` es el motivo; `0` sin salida no aprueba, solo deja el flujo normal de permisos; para decidir por JSON, `0` más `hookSpecificOutput` con `permissionDecision`. Con otro código, un JSON válido en `stdout` decide por sí solo (también puede denegar); sin JSON es un error no bloqueante. `PostToolUse` no puede bloquear (su `2` solo muestra `stderr`).
- **`try/except` no basta.** Si el hook agota su `timeout`, no arranca o sale con un código distinto de `0` y `2` sin JSON válido, Claude Code (≥2.1.295) sigue adelante. Lo único que bloquea es `"onFailure": "block"` en la configuración del hook (sin efecto en `Stop`, `SubagentStop`, `TaskCompleted`, `TeammateIdle` ni en hooks en segundo plano).
- **Bucle en `Stop`.** Un hook `Stop` que sale con `2` mientras algo siga fallando reentra sin fin: lee `stop_hook_active` del payload y sal con `0` si es `true`.
- **Los errores de uso de `argparse` salen con `2`**, el mismo código que BLOCK. En un hook es fail-closed y aceptable; en una CLI humana documenta el código.
- **`suggest_on_error` y `color` por defecto.** En 3.14, `color=True` es el defecto pero `suggest_on_error` es `False`; en ≥3.15 ambos son `True`. Pásalo explícito si el script corre en 3.14. `NO_COLOR` y stderr sin tty ya los respeta `argparse`: no repliques esa lógica.
- **`select.select([sys.stdin])` lanza `OSError` en Windows**, y `sys.stdin.read()` puede bloquearse si el emisor no cierra el pipe. Comprueba `sys.stdin.isatty()` antes de leer.
- **`exclude-newer` es un corte absoluto UTC**, no una ventana móvil: renuévalo a mano al actualizar dependencias y vuelve a ejecutar `uv lock --script`.
- **`[tool.ty.environment] python-version`** en la cabecera hace que `ty` verifique el script sin tocar el `pyproject.toml` del proyecto. `ty` necesita además ver las dependencias del script: `uv run --with <paquete> --with ty ty check <archivo>`.
- **Sin `--dry-run` no es idempotente.** Toda herramienta con efectos secundarios lo ofrece; en dry-run no se escribe ni se ejecuta nada, solo se informa por stderr o en el JSON.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-CLI-01 | CRITICAL | Revisar la CLI o el hook; `./tool ... 2>/dev/null \| python -m json.tool` (con NDJSON, `--json-lines`) | Hay logs, banners o diagnósticos en `stdout` cuando este es canal de datos o protocolo (R-39) |
| CR-CLI-02 | CRITICAL | Probar con stdin vacío, JSON malformado y una excepción forzada, comprobando que salen con 2; `grep -rn 'extra="forbid"' src scripts` | Un hook de seguridad falla abierto ante error interno o excepción no controlada, o aplica `extra="forbid"` a payloads ajenos (R-39) |
| CR-CLI-03 | WARNING | Revisar los `.py` autónomos; `grep -L '^# /// script' scripts/*.py` lista los que no tienen cabecera (revisión manual: solo importan los scripts autónomos, no los módulos de un paquete) | Script operativo sin cabecera PEP 723 (`# /// script`, `requires-python`, `exclude-newer`) o ejecutado fuera de `uv run --script` (R-40) |

## Referencias

- [references/contrato-hooks.md](references/contrato-hooks.md): contrato de canales, códigos de salida, fail-closed, stdin y entrada tolerante. Ábrelo al escribir o revisar un hook.
- [references/pep723.md](references/pep723.md): bloque PEP 723, `exclude-newer`, lockfile de script, `ty`, arranque en frío y versiones verificadas. Ábrelo al crear o fijar un script.
- [references/ejemplos.md](references/ejemplos.md): hook completo verificado y contrastes ❌/✅ (stdout contaminado, fallo abierto). Ábrelo para copiar la estructura.

## Skills hermanas

- `python-architecture`: `pyproject.toml`, uv, layout y publicación cuando el script pasa a ser paquete.
- `python-errors-security`: excepciones, `subprocess`, I/O atómico y secretos dentro de la herramienta.
- `python-testing`: pytest de la CLI, tests de integración por stdio y CI.
- `python-versions`: qué trae 3.14 y 3.15 (`lazy import`, `argparse`) y cómo fijar `requires-python`.
