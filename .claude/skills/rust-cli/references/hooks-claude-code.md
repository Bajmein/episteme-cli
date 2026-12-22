# Hooks `PreToolUse` de Claude Code en Rust

Protocolo según la documentación oficial de hooks de Claude Code (code.claude.com/docs/en/hooks), comprobada en diciembre de 2026. El protocolo cambia: reléela antes de depender de un detalle.

## Entrada

El hook recibe un JSON por stdin con, entre otros, `tool_name`, `tool_input`, `hook_event_name`, `session_id` y `cwd`. El agente añade campos con el tiempo.

## Dos vías de salida: no las mezcles

| Vía | Cómo | Efecto |
|---|---|---|
| a | exit `0` y en stdout `{"hookSpecificOutput":{"hookEventName":"PreToolUse","permissionDecision":"deny","permissionDecisionReason":"..."}}` | decisión explícita |
| b | exit `2` y el motivo en stderr | bloquea; stderr llega al agente |
| sin salida | exit `0` y stdout vacío | flujo normal de permisos: el silencio **no** aprueba |

Con cualquier otro código (1, 3…), un JSON válido en stdout decide por sí solo y el código se ignora; sin JSON válido es un error no bloqueante y la acción sigue. Para dar una decisión JSON, sal con 0. Los códigos «semánticos» propios no sirven en un hook. Exit 2 en `PreToolUse` bloquea aunque el JSON diga `allow`.

`"onFailure": "block"` (≥ Claude Code 2.1.295; en hooks `mcp_tool`, ≥2.1.328), en la configuración de un hook `command`, `http` o `mcp_tool`, es lo único que cubre lo que el proceso no controla: timeout, fallo de arranque (script inexistente), salida con un código distinto de 0 y 2 (aunque el JSON diga `allow`) o JSON inválido. Con él, el fallo cuenta como un exit 2. No tiene efecto en `Stop`, `SubagentStop`, `TaskCompleted`, `TeammateIdle` ni en hooks en segundo plano (`async`, `asyncRewake`).

## Fallar cerrada

Una guardia de seguridad bloquea ante cualquier error interno o entrada ilegible: exit 2 (o `deny` en JSON). Una guardia que sale con 1 ante un error deja pasar justo lo que debía parar. El snippet de `ejemplos.md` sale con 2 en `main` ante cualquier `Err` (incluida una entrada que no es un objeto JSON). Eso solo cubre errores dentro del proceso; para timeout o fallo de arranque, añade `onFailure: "block"` a la configuración del hook.

## `serde`

- Entrada **tolerante**: sin `#[serde(deny_unknown_fields)]` en el protocolo de otro programa (un campo nuevo como `session_id` haría fallar la deserialización y, saliendo con 2, bloquearía todo). `deny_unknown_fields` sí vale para configuración propia.
- `#[serde(default)]` u `Option` en lo que pueda faltar. Ojo: `default` y `Option` cubren campos ausentes, no de otro tipo (un `tool_input` que sea una cadena, o `tool_name: null`, falla y, saliendo con 2, bloquea). Si el tipo puede variar entre herramientas, deserializa esa parte como `serde_json::Value` o con un deserializador indulgente.
- Estricto con lo que **emites**: structs tipadas con `#[serde(rename_all = "camelCase")]` para `hookSpecificOutput`, `hookEventName`, `permissionDecision`, `permissionDecisionReason`.
- `serde_json::to_writer` sobre `stdout().lock()` evita el `String` intermedio. Forma conocida: structs; forma variable: `serde_json::Value`.

## Diseño

- Separa la lógica pura (`decide(&HookInput) -> Option<HookOutput>`) de la E/S: se testea sin procesos.
- Un subcomando auxiliar (`check <comando>`) permite probar las reglas a mano.
- Procesos hijos: `Command::new(prog).args([...])`, sin shell; nunca `sh -c` con datos externos.
- Un binario compilado arranca en milisegundos: es la razón para escribir un hook en Rust frente a un script con intérprete, porque corre antes de cada llamada a la herramienta.
