# Contrato de CLIs y hooks consumidos por agentes

## 1. Canales

- `stdout`: solo la carga útil estructurada (JSON de un documento o NDJSON). Una línea humana, un `print` de depuración o una secuencia ANSI lo invalida.
- `stderr`: todo lo demás (diagnóstico, progreso, trazas, avisos). Escribe con `sys.stderr.write(...)` o `logging` configurado a `stderr`; `print(..., file=sys.stderr)` también vale.
- Un `print()` suelto en una dependencia o en código de depuración rompe el canal: prueba con `./tool ... 2>/dev/null | python -m json.tool`.
- `logging.basicConfig()` escribe en `stderr` por defecto; no lo apuntes a `stdout`.

## 2. Códigos de salida

| Código | Significado | Uso |
|---|---|---|
| `0` | Éxito / ALLOW | Resultado válido en `stdout` |
| `1` | Error operacional o de entrada | Fallo del script que no es un veredicto de política |
| `2` | Bloqueo intencional (BLOCK) | Veredicto de política; en hooks de seguridad también cualquier error interno |

- Documenta la convención en `--help`.
- Claude Code (referencia oficial de hooks):
  - `0` sin salida no aprueba la acción: no hay decisión y la llamada sigue el flujo normal de permisos. Para decidir por JSON, sal con `0` e imprime `hookSpecificOutput` con `hookEventName` y `permissionDecision` (`"allow"`, `"deny"`...) y `permissionDecisionReason`.
  - `2` bloquea (en los eventos que pueden bloquear) y `stderr` es el motivo que ve el agente. En `PreToolUse` sigue bloqueado aunque el JSON diga `allow`.
  - Con cualquier otro código, un JSON válido en `stdout` decide por sí solo (también puede denegar) y el código se ignora; sin JSON válido es un error no bloqueante y la acción sigue. Para dar una decisión JSON, sal con `0`.
  - `PostToolUse` no puede bloquear: la herramienta ya corrió y su `2` solo muestra `stderr` al agente.
  - `Stop` con `2` impide que el agente pare y sigue la conversación; el payload trae `stop_hook_active`, que es `true` si ya continúa por un hook `Stop`. Si no lo miras y la condición no se resuelve, entra en bucle: sal con `0` cuando sea `true`.
- Python sale con `1` ante una excepción no capturada: en un hook de seguridad es un fallo abierto. Captura `Exception` en el punto de entrada y devuelve BLOCK.
- Los errores de uso de `argparse` (`parser.error`) salen con `2`; coincide con BLOCK, lo que es aceptable (fail-closed) en un hook.

## 3. Fail-closed

Falla cerrado todo lo que impida demostrar que la acción es segura:

- JSON malformado o `ValidationError`.
- stdin vacío, ausente o con timeout del hilo lector.
- Excepción inesperada en la lógica.
- Ruta o recurso que no se puede leer para decidir.

Falla abierto solo un hook que observa o audita sin poder bloquear, y entonces lo declara en `stderr`.

El `try/except` con `2` solo cubre errores dentro del proceso. No cubre que el hook agote su `timeout`, no arranque (script inexistente), salga con un código distinto de `0` y `2` sin JSON válido o imprima JSON inválido: en Claude Code (≥2.1.295) todo eso es no bloqueante. Lo único que lo bloquea es `"onFailure": "block"` en la configuración del hook (`command`, `http` o `mcp_tool`), que lo trata como un `2` (con él, un código distinto de `0` y `2` cuenta como fallo aunque el JSON diga `allow`). No tiene efecto en `Stop`, `SubagentStop`, `TaskCompleted` ni `TeammateIdle`, ni en hooks en segundo plano.

```json
{ "type": "command", "command": "uv", "args": ["run", "--script", "policy_guard.py", "check"], "onFailure": "block" }
```

## 4. Entrada tolerante, salida estricta

- Payload de entrada ajeno al script: `model_config = ConfigDict(extra="ignore")`. Con `extra="forbid"`, el primer campo que añada el protocolo tumba el hook (CR-CLI-02).
- Valida lo que el hook usa (tipos, rangos) y nada más.
- Salida propia: modelo estricto con un campo de versión si el consumidor lo necesita; serializa con `model_dump_json()` o `json.dumps(..., ensure_ascii=False)`.
- Sin Pydantic: `json.loads` más comprobaciones explícitas de las claves usadas, ignorando el resto.

## 5. Leer stdin sin colgarse

- `select.select([sys.stdin], ...)` solo acepta sockets en Windows (`OSError`); en POSIX `sys.stdin.read()` puede bloquearse si el emisor no cierra el pipe.
- Patrón portable: si `sys.stdin is None` o `sys.stdin.isatty()`, no hay entrada; si no, un hilo `daemon` hace `read()` y lo entrega por `queue.Queue(maxsize=1)`; el principal espera con `get(timeout=...)`.
- Decide qué significa `queue.Empty` según la regla de fail-closed (sección 3). El plazo corto (0,3 a 1 s) basta cuando el host envía el JSON de inmediato; sé generoso si no.
- Si el host siempre cierra el pipe, `sys.stdin.read()` directo es más simple y correcto.

## 6. Idempotencia, dry-run y color

- Toda herramienta con efectos secundarios ofrece `--dry-run` y es idempotente al repetirse.
- `argparse` (≥3.14) acepta `color=` y `suggest_on_error=`. `color=True` es el defecto desde 3.14 y respeta `NO_COLOR` y que el stream sea un tty; no hace falta recalcularlo. `suggest_on_error` es `True` por defecto solo desde 3.15.
- En parsers cuya salida lee una máquina, `color=False` elimina cualquier duda de ANSI.

## 7. Arranque en frío

- Subcomandos pesados: ≥3.15 `lazy import` (PEP 810); en 3.14, importa dentro del manejador y, si el proyecto usa ruff, añade el módulo a `banned-module-level-imports`.
- Mide antes de mover imports: `python -X importtime tool.py --help 2> imports.log`.
- Con muchos subcomandos o autocompletado, `typer` o `click` ahorran boilerplate; el contrato de las secciones 1 a 4 no cambia.
