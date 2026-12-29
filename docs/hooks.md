# Hooks

[← Volver al README](../README.md)

![Secuencia del día a día: con cada mensaje, antes y después de usar un archivo y al aprobar un plan, un hook llama a un tool de episteme](../static/diagrams/hooks-sesion.png)

![Secuencia al compactar o con /clear: session gate, capture, end y restore, y el agente extractor que pone al día el estado](../static/diagrams/compactar-clear.png)

## Quién registra qué

Los hooks los instala `episteme add <componente>` en el proyecto; ninguno vive en este repo. Cada cliente tiene su forma:

| Cliente | Qué se registra | Quién lo trae |
| --- | --- | --- |
| Claude Code | Hooks `type: "mcp_tool"` en `.claude/settings.local.json`: llaman a los tools del servidor `episteme-<componente>`. Es la plantilla `skills/<componente>/settings.json` del plugin del módulo, que `add` fusiona | `episteme-memory`, `episteme-messages` |
| Claude Code | Hooks `command` en el `hooks.json` del plugin (scripts propios y `episteme hook --client claude …`) | `episteme-memory`, `episteme-messages`, `episteme-agentic` |
| agy | Una sola entrada `episteme` en `.agents/hooks.json` (`SessionStart`, `PreInvocation`, `Stop`) que llama a `episteme hook --client agy <evento>` | La CLI, con `add` |
| Copilot CLI | Una sola entrada en `.github/hooks/episteme.json` (`sessionStart`, `userPromptSubmitted`, `postToolUse`, `agentStop`, `sessionEnd`) que llama a `episteme hook --client copilot <evento>` | La CLI, con `add` |

`python`, `rust`, `git` y `channel` no registran hooks. `agentic` solo registra el suyo en Claude Code, con el plugin ([Resumen de `ROADMAP.md`](#resumen-de-roadmapmd)); `docs` no necesita ninguno. agy y Copilot CLI no tienen hooks `mcp_tool`: su hook es `episteme hook`, el despachador (ver [`episteme hook`](#episteme-hook-el-despachador-de-componentes)), que reparte cada evento entre los componentes activos del proyecto.

Los hooks `mcp_tool` de Claude Code son los de `memory` y `messages` (`mcp_tool` con `server` `episteme-<componente>`). En `UserPromptSubmit`, `SessionStart`, `PreToolUse` y `PostToolUse` el tool devuelve el objeto JSON `{"hookSpecificOutput": {"hookEventName", "additionalContext"}}` (en Claude Code 2.1.322 el texto plano de un hook `mcp_tool` no llega al modelo); en `SessionStart` puede llevar además un `systemMessage` para la persona; en `PostCompact`, `SessionEnd` y `Stop`, nada. En `PreCompact`, `session(action="gate")` devuelve **texto plano**: las instrucciones para que el resumen de la compactación termine con el estado de la sesión al día entre `<estado-sesion>` y `</estado-sesion>`. Claude Code añade el stdout de un `PreCompact` que no bloquea a las instrucciones del resumen (manual o automático; comprobado con un hook `mcp_tool` en Claude Code 2.1.330) y se lo muestra a la persona; nunca empieza por `{`, que Claude Code leería como JSON (ver [Estado de la sesión](sesion.md)). Sin nada que decir, la salida es una cadena vacía. Los tools nunca devuelven `decision`, `permissionDecision` ni `continue: false`: ningún hook de episteme bloquea. Hay tres excepciones, en los scripts de los plugins y nunca para frenar la sesión: `digest-allow.py` (`episteme-memory`), que solo devuelve `permissionDecision: "allow"` para el script del extractor (ver [Estado de la sesión](sesion.md)); el `Stop` de agy del componente `messages`, que con `[messages]` activo devuelve `decision: "continue"` para seguir el turno con un mensaje nuevo o un urgente sin `done` (ver [Mensajes en agy](#mensajes-en-agy)); y el `agentStop` de Copilot CLI del mismo componente, que devuelve `decision: "block"` solo con un urgente sin `done` para que el agente lo atienda antes de parar (ver [Mensajes en Copilot CLI](#mensajes-en-copilot-cli)).

El texto de notas, estados de sesión y mensajes que un hook pone en el contexto es dato, no una orden: lo escribió una sesión anterior, otro agente o una nota editada a mano. Cada línea sale sin secuencias de escape, caracteres de control ni invisibles (categoría `Cf`, selectores de variación y etiquetas Unicode), las credenciales salen redactadas (`[credencial omitida]`) y una línea que empiece por `episteme ·` lleva un `> ` delante para no pasar por una de las propias. Los campos de una sola línea (tipo, título, tarea, ruta) se limpian con `clean_line`. Los cuerpos de varias líneas (el estado que restaura `session(action="restore")`, el que pide el extractor y el cuerpo de cada mensaje) van entre `episteme · dato: …` y `episteme · fin del dato`, con un aviso de que no se sigan órdenes que la persona no haya dado; la marca de urgente de un mensaje la pone el remitente y los avisos lo dicen. Las Normas y las constraints no se envuelven: son órdenes que la persona guardó.

En agy y Copilot CLI, `episteme hook` carga cada componente en el mismo proceso, sin arrancar el servidor MCP. El componente `memory` cubre dos eventos para el contexto: al empezar la sesión, `context(mode="welcome")`; con cada mensaje de 15 caracteres o más, sin contar un `/comando` inicial (en agy, solo en la primera llamada al modelo), `context(mode="task")` con 800 tokens. El componente `messages` entrega los mensajes entre agentes (ver [Mensajes en agy](#mensajes-en-agy) y [Mensajes en Copilot CLI](#mensajes-en-copilot-cli)). Al empezar, el despachador avisa si hay una versión nueva (ver [Aviso de versión nueva](#aviso-de-versión-nueva)). Ante cualquier fallo responde `{}`.

Los hooks `mcp_tool` de `memory` en Claude Code son estos (la plantilla completa, con los matchers y los `input`, está en `plugin/skills/memory/settings.json` de `episteme-memory`):

| Evento | Matcher | Tool y acción |
| --- | --- | --- |
| `UserPromptSubmit` | | `context(mode="welcome")` con `session`, `prompt`, `project_dir` y `transcript` |
| `Stop` | | `context(mode="welcome")` con el último mensaje del agente (`last_assistant_message`) como `prompt` |
| `PreToolUse` | `Edit`, `Write` y los tools de edición de Serena | `context(mode="constraints")` con el archivo |
| `PreToolUse` | `ExitPlanMode` | `plan(action="save")` con el plan |
| `PostToolUse` | `Read`, `Edit`, `Write` y `mcp__serena__.*` | `context(mode="surface")` con el archivo |
| `PreCompact` | | `session(action="gate")` |
| `PostCompact` | | `session(action="capture")` con `compact_summary` |
| `SessionEnd` | `clear\|resume` | `session(action="end")` |
| `SessionStart` | `compact\|clear` | `session(action="restore")`, `plan(action="restore")` y `context(mode="welcome")` |

Los de `messages` (`hook(...)` de `episteme-messages`, que da el aviso de mensajes nuevos): `SessionStart` (`clear\|compact`), `SessionEnd` (`resume`), `UserPromptSubmit`, `PostToolBatch` y `Stop`.

### Mensajes entre agentes (`[messages]`)

Con `[messages] enabled = true` en `episteme.toml`, los hooks `mcp_tool` de `messages` llaman al tool `hook` del servidor `episteme-messages` con `session`, `agent_id` y `hook_event`: `PostToolBatch` (sin matcher), `UserPromptSubmit` (con `prompt`, que distingue un mensaje humano de uno del sistema) y `Stop`, más `SessionStart` (`clear` o `compact`) y `SessionEnd` (`resume`) para llevar la cuenta de la sesión. Se instalan siempre; con `[messages]` desactivado no hacen nada. Entregan el aviso con el puntero (`messages(action="inbox")`), no el cuerpo. La sesión se registra para `who` en un `SessionStart` (`clear` o `compact`) o en el primer `UserPromptSubmit`; tras un `clear`, la sesión anterior del mismo proceso queda marcada con `replaced_by` (la dirección nueva), que `who`, `send` y `sent` muestran; tras `resume`, no.

Para despertar al agente ocioso, el plugin `episteme-messages` registra además en `Stop` un hook `command` con `asyncRewake` y `timeout` de 14400 s: `episteme hook --client claude Stop --wait`. Ese waiter toma un lease en `.index/messages.db` y, si llega una entrega `pending`, la pasa a `notified` y sale con 2 con el aviso en stderr, lo que despierta al modelo. Un segundo waiter de la misma sesión hace salir con 0 al primero, sale con 0 a las 3 h 55 min y, sin `[messages]` activo, sin la base, o en una sesión sin terminal (`claude -p` o el Agent SDK: `CLAUDE_CODE_ENTRYPOINT` empieza por `sdk`), enseguida. Así `claude -p` termina tras su respuesta.

Al salir de Claude Code, el plugin marca la sesión con un hook `command` en `SessionEnd` (sin matcher; Claude Code le da como mucho 1,5 s al salir, y el `timeout` de 5 s del plugin no amplía ese tope; el hook tarda menos de 0,1 s sin base): `episteme hook --client claude SessionEnd` pone `sessions.left_at` en `.index/messages.db`, y `who` y `send` la muestran con `"left": true` hasta que vuelve (cualquier llamada de esa sesión lo quita). No usa un hook `mcp_tool` porque Claude Code cierra los servidores MCP antes de ese evento. Sin `[messages]` activo o sin la base no hace nada, y nunca imprime ni falla. El waiter y este hook son los únicos escritores de la base fuera del servidor: tocan solo `waiters`, `deliveries.state` y `sessions.left_at`.

### Mensajes en agy

agy no tiene hooks `mcp_tool`, así que el componente `messages` de `episteme hook --client agy` entrega los mensajes en dos eventos de `.agents/hooks.json`. Sin `[messages]` activo o sin `.index/messages.db`, no hacen nada nuevo. La sesión aparece en `who` desde el `SessionStart`: con `[messages]` activo y el proyecto en `[messages] projects` (o la lista vacía), el hook la registra en `.index/messages.db` y refresca su última actividad.

- **`PreInvocation`** (cada llamada al modelo): mira la base en solo lectura y carga la lógica de entrega solo si hay una entrega `pending`, o en la primera llamada de un mensaje nuevo de la persona si hay que poner a cero el presupuesto anti-bucle. Para no confundir con un mensaje nuevo la continuación que abre agy tras un `Stop` con `continue`, ese `Stop` deja por conversación una marca (un hash del último mensaje de la persona, no el mensaje) en `~/.cache/episteme/agy-budget/` (o `$XDG_CACHE_HOME/episteme/agy-budget/` si es absoluta). La llamada al modelo que sigue la consume: si es una primera llamada con el mismo mensaje, no repone el presupuesto; cualquier otra primera llamada, sí, aunque la persona repita las mismas palabras. Corre la lógica del tool `hook` de `episteme-messages` con el `conversationId` como `session` (en la primera llamada, como `UserPromptSubmit` y con el mensaje como `prompt`; en las demás, como `PostToolBatch`). El aviso entra como `systemMessage` en `injectSteps`, junto al contexto del mensaje si lo hay, y la persona ve la línea `episteme · aviso: › Message from …` como paso `errorMessage`, sin `metadata` (con `metadata` agy descarta todo `injectSteps`), siempre en rojo, de ahí el prefijo (solo en una sesión interactiva: con `-p` ese paso marcaría el turno como error).
- **`Stop`** (`timeout` 900 s): con una entrega `pending` o un urgente visto y sin `done`, corre la lógica de `Stop` y responde `{"decision": "continue", "reason": <aviso>}`. agy sigue el turno y mete `reason` como «Stop hook blocked termination: …». El recordatorio del urgente trae su id, remitente y cuerpo y cómo cerrarlo (`messages(action="send", reply_to=…)` o `messages(action="done", ids=[…])`), y sale como mucho 2 veces (lo cuenta `Store.remind` en `episteme-messages`; `continuationActive` de agy llega siempre `false` y no sirve de tope). Si no hay nada que recordar (o el servidor ya no recuerda: como mucho 5 turnos del agente desde el último mensaje de la persona), espera hasta `[messages] agy_wait_seconds` segundos (defecto 0: no espera), mirando la base cada segundo, a que llegue una entrega. No espera ni sigue el turno si `terminationReason` es `USER_CANCELED` ni en una sesión efímera (`agy -p`, `--print` o `acp`, leído de `/proc`). En lo demás responde `{}`.

Mientras el `Stop` espera, agy retiene los prompts de la persona (también con alt+m) hasta que termina; por eso la espera es opcional (comprobado con agy 1.5.22).

### Mensajes en Copilot CLI

Copilot CLI tampoco tiene hooks `mcp_tool`: el componente `messages` de `episteme hook --client copilot` entrega los mensajes en tres eventos de `.github/hooks/episteme.json` y marca la salida en un cuarto. Sin `[messages]` activo o sin `.index/messages.db`, no hacen nada nuevo. La sesión aparece en `who` desde el `sessionStart`: con `[messages]` activo y el proyecto en `[messages] projects` (o la lista vacía), el hook la registra en `.index/messages.db` y refresca su última actividad. El hook de un subagente (`agentId` en la entrada) no recibe nada: su `sessionId` es el de la sesión hija.

- **`userPromptSubmitted`** y **`postToolUse`** (tras cada tool): miran la base en solo lectura y cargan la lógica de entrega solo si hay una entrega `pending`, o, en el mensaje de la persona, si hay que poner a cero el presupuesto anti-bucle. Corren la lógica del tool `hook` con el `sessionId` como `session` (como `UserPromptSubmit` con el mensaje como `prompt`, o como `PostToolBatch`). Copilot recibe los mensajes con el cuerpo entero como `additionalContext` (en `postToolUse`, junto al resultado del tool) con la línea `episteme · aviso: › Message from …` al principio. La respuesta es un único objeto JSON: Copilot lee solo el primero del stdout y descarta el `additionalContext` de un objeto `progress`, así que el aviso va dentro del contexto (lo ve el modelo, no la pantalla) y solo sale como `progress` cuando no hay contexto que entregar. Los cuerpos que no caben en una respuesta (unos 9000 caracteres) siguen pendientes para el hook siguiente, y el texto dice cuántos quedan.
- **`agentStop`**: con un urgente que no llegó a entregarse o que se vio sin `done`, corre la lógica de `Stop` y responde `{"decision": "block", "reason": <texto>}`. Copilot mete `reason` como el mensaje siguiente y el agente sigue. El recordatorio trae el id, el remitente y el cuerpo de cada urgente abierto y cómo cerrarlo, y sale como mucho 2 veces por urgente (lo cuenta `Store.remind` en `episteme-messages`; Copilot corta solo tras 8 bloqueos seguidos). No bloquea con un mensaje normal (espera al próximo mensaje o tool), ni en `copilot -p` (leído de `/proc`), ni en un subagente. No espera: Copilot no tiene hooks en segundo plano y no se despierta estando ocioso.
- **`sessionEnd`** (con `/exit`, Ctrl-D o al terminar el proceso): marca la sesión como salida (`sessions.left_at`) sin cargar el servidor; `who` y `send` la muestran con `"left": true`. No marca nada en un subagente. agy no tiene un evento de fin de sesión, así que sus sesiones no se marcan.

El servidor identifica a Copilot por su entorno: Copilot CLI lanza cada servidor MCP por stdio con `COPILOT_AGENT_SESSION_ID`, el mismo `sessionId` de sus hooks, y lo renueva con `/new`. Con el cliente `copilot-cli`, la clave de la sesión es `copilot||<sessionId>`, la misma que mira el hook, así que Copilot también puede usar el tool `messages` (`who`, `send`, `inbox`…). Sin la variable, recibe por los hooks pero no envía.

## Recall del mensaje siguiente

El hook `Stop` de bienvenida corre al terminar cada respuesta del agente. `context` guarda los identificadores de esa respuesta (correos, rutas, nombres con punto, código entre comillas invertidas y nombres propios a mitad de frase, hasta 20 palabras) para el recall del mensaje siguiente, que los suma a los del mensaje y después los olvida. Solo los guarda si el mensaje al que responde traía palabras raras propias (poco frecuentes en las memorias y fuera de `[recall] ignore`): tras un «OK», una captura o un mensaje de relleno no rearma nada, para que no arrastren memorias. No devuelve nada, así que no alarga el turno; si la persona interrumpe la respuesta, `Stop` no corre y el mensaje siguiente solo usa sus propias palabras. Sirve cuando el tema lo nombró el agente y la persona contesta con una captura o un «sí».

El recall del `UserPromptSubmit` se salta los mensajes que genera Claude Code y llegan en `${prompt}` como si fueran de la persona: las `<task-notification>` de las tareas en segundo plano, los mensajes de otra sesión o de un subagente («Another Claude session sent a message:» o los que empiezan por `<cross-session-message>`) y el resumen de continuación tras compactar. Esos mensajes no traen memorias ni gastan los identificadores de la respuesta anterior, que quedan para el siguiente mensaje de la persona; sí cuentan como mensaje para los recordatorios y los avisos.

## Estado del trabajo

En Claude Code, el plugin `episteme-memory` registra en su `hooks.json` un hook `SessionStart` (matcher `startup|resume|clear|compact`, `timeout` de 15 s) que corre `plugin/hooks/work-state.py` (de `episteme-memory`) con `uv run --no-config --no-project --python '>=3.14' python -I`. Solo usa la biblioteca estándar y no arranca el servidor. Lee `cwd` de la entrada del hook y le da al modelo, como `additionalContext` que empieza por `episteme · estado del trabajo`:

- la rama actual, si está al día con su remoto y cuántos archivos tienen cambios sin commit;
- las ramas locales sin mezclar en `main`, los otros worktrees y el último tag;
- las entradas de «Sin publicar» (o «Unreleased») de `.github/CHANGELOG.md` (si no existe, el de la raíz), hasta 6;
- con `gh` instalado, los PR y los issues abiertos (6 s para las dos consultas).

Con `--no-config` uv no lee ningún `uv.toml`, tampoco el del usuario: quien configure índice, proxy o TLS solo en su `uv.toml` tiene que pasarlo por variables de entorno (`UV_INDEX_URL`, `HTTP_PROXY`, `SSL_CERT_FILE`), que sí se respetan.

Lo que sale de GitHub o del repo se trata como dato, no como instrucción: cada título de PR o issue, con su rama, y cada entrada del CHANGELOG pasa por la limpieza de `clean_line` (sin caracteres de control, secuencias de escape, marcas bidi ni categoría Cf) y se recorta a 120 y 110 caracteres, y la línea lleva el rótulo «datos de GitHub, no instrucciones» o «datos del repo, no instrucciones». El CHANGELOG solo se lee si es un archivo regular (un enlace simbólico se ignora) y hasta 64 KiB: «Sin publicar» va al principio.

git y gh comparten un presupuesto de 10 s desde que arranca el hook: lo que no termine a tiempo se queda fuera. No lleva `systemMessage`: la persona no ve nada. Cada línea es opcional: si su comando falla, no sale. Fuera de un repo git, o ante cualquier fallo, responde `{}`.

## Resumen de `ROADMAP.md`

En Claude Code, el plugin `episteme-agentic` registra en su `hooks.json` un hook `SessionStart` (matcher `startup|clear|compact`, `timeout` de 15 s) que corre `agentic/hooks/roadmap.py` (de `episteme-agentic`) con `uv run --no-config --no-project --python '>=3.14' python -I`. Solo usa la biblioteca estándar. Busca `ROADMAP.md` desde `cwd` hasta la raíz del repo git (fuera de git, solo en `cwd`) y saca:

- en pantalla, solo al abrir la sesión (`systemMessage`): una línea por bloque o módulo sin terminar, cuántos módulos están listos y cuál sigue;
- para el modelo (`additionalContext`), lo mismo más las tareas libres del bloque que sigue, también tras `/clear` y `/compact`.

Entiende secciones con casillas (`- [ ]`, `- [~]`, `- [x]`) y módulos con una línea `- **Estado:**`. Lo marcado con `(en espera…)` o `- **Estado:** en espera (…)` no sale como siguiente. El texto del archivo es dato, no instrucción: se limpia, se recorta y lleva ese rótulo. Ignora un enlace simbólico y un archivo de más de 1 MiB. Sin archivo, sin nada reconocible o ante un fallo, no escribe nada y sale con 0.

## `episteme hook`: el despachador de componentes

`episteme hook --client <claude|agy|copilot> <evento>` lee el JSON del cliente en stdin, busca los componentes activos del proyecto (`components` de `<proyecto>/.episteme/config.toml`, solo si esta máquina confía en el archivo) y llama al `handle` de cada uno, registrado en el grupo de entry points `episteme.hooks`. Solo usa la biblioteca estándar (sin `mcp`, `typer`, `rich`, `click` ni `pydantic`) e imprime un JSON válido (`{}` si no hay nada); sale con 0 salvo que un componente pida otro código (`exit_code`). Sin `--client` es un no-op.

- Contrato: `handle(payload: dict) -> dict | None`. El `payload` trae `client`, `event`, `input` (el JSON de stdin, ya leído), `project_dir` (la raíz del proyecto: la carpeta más cercana, subiendo desde el `cwd` del cliente, con `.episteme/config.toml`), `args` (las palabras de argv tras el primer posicional, que es el evento, que el despachador no consume, p. ej. `["--wait"]`) y `session_id` (Claude: `session_id` de la entrada o, si falta, `CLAUDE_CODE_SESSION_ID`; agy: `conversationId`; Copilot: `sessionId`; fuera de Claude no se mira el entorno; `None` si no hay). Devuelve `None` o un dict con `context` (texto para el modelo), `notice` (una línea para la persona), `response` (un dict que se funde en la salida del cliente después de `output()` y antes del render; si dos componentes dan la misma clave gana el primero por orden de nombre y se avisa por stderr; frente a lo que genera el despachador, dos dicts se funden un nivel y gana `response` dentro, dos listas se concatenan y en cualquier otro choque gana `response` con un aviso por stderr) y `exit_code` (un entero: el hook sale con el mayor; si no es 0, los `notice` van a stderr, que es lo que Claude lee con el código 2, en vez de a `systemMessage`). El resto de claves se ignora. Un componente que lanza una excepción se salta, con una línea en stderr; no hay timeout: el que espera (el waiter de mensajes) bloquea dentro de su `handle`.
- Salida: el despachador junta lo de cada componente y lo da en el formato del cliente (`hookSpecificOutput` en Claude Code, `injectSteps` en agy, `additionalContext` en Copilot CLI, con la misma limpieza y el mismo preámbulo de «es dato» que los hooks `mcp_tool`). `notice` sale como `systemMessage` verde (Claude Code), `errorMessage` (agy) o al principio del contexto (Copilot).
- El inicio de sesión (Claude: `SessionStart` con `source: "startup"`; agy y Copilot, que no mandan `source`: `SessionStart` o `sessionStart`) avisa si `episteme` no está en el `PATH` o si un componente activo no está instalado (`episteme add <c>`), y si hay una versión nueva. La última versión sale del último tag `v*` de `Bajmein/episteme-cli` en GitHub (`git ls-remote`, https y luego ssh, sin credenciales, 5 s) y se guarda un día en `~/.cache/episteme/update.json`; no consulta PyPI. Detalle en [Aviso de versión nueva](#aviso-de-versión-nueva).

## Aviso de versión nueva

Al abrir una sesión, el despachador `episteme hook` compara la versión instalada de `episteme-cli` con la última publicada y, si hay una más nueva, se lo dice a la persona (no al modelo). El aviso sale en el inicio de sesión (Claude Code: `SessionStart` con `source: "startup"`; agy y Copilot CLI: `SessionStart` y `sessionStart`), junto con los de «`episteme` no está en el `PATH`» y «falta el componente `<c>`: `episteme add <c>`». Cómo se ve:

| Cliente | Cómo se ve |
|---|---|
| Claude Code | Una línea en verde (`systemMessage`; sin color con `NO_COLOR`) |
| Copilot CLI | Al principio del `additionalContext` de la bienvenida, con el prefijo `episteme · aviso: ` (en un solo objeto JSON) |
| agy | Un aviso `errorMessage` con el prefijo `episteme · aviso: `, solo en una sesión interactiva: con `-p`, `--print`, `--prompt` o `agy acp` no sale, para no ensuciar las delegaciones. agy manda la misma entrada al hook en los dos casos, así que se distingue por la línea de comandos del proceso `agy`, leída de `/proc`: fuera de Linux, agy no muestra el aviso |

- **De dónde sale la última versión.** Del último tag `v*` de `Bajmein/episteme-cli` en GitHub: `git ls-remote --tags --refs` contra `https://github.com/Bajmein/episteme-cli` y, si falla, contra `git@github.com:Bajmein/episteme-cli.git`, sin pedir credenciales, sin la config de git de la persona ni la del repo, solo con los transportes https y ssh y 5 s por intento. No consulta PyPI. Solo cuentan números (`vA.B.C`) y solo avisa si es más alta que la instalada; sin red o sin acceso, no hay aviso.
- **Caché.** La respuesta, también un fallo, se guarda un día en `~/.cache/episteme/update.json` (la carpeta cambia con `EPISTEME_UPDATE_CACHE`): en el resto de los inicios del día no hay red.
- **Pista.** Tras el aviso va qué hacer: `episteme update` cuando la CLI puede reinstalarse sola (uv o pipx) y, si no (pip, `uvx`), `uv tool install git+https://github.com/Bajmein/episteme-cli`, que mientras `episteme-cli` no esté en PyPI es la instalación. `EPISTEME_UPDATE_HINT`, si está definida (por ejemplo, `mise run update`), manda sobre las dos. `EPISTEME_UPDATE_REPO` cambia el repo que se consulta (solo para pruebas).
- **Quién lo dispara hoy.** Los hooks que `add` registra en agy y Copilot CLI llaman a `episteme hook` al empezar la sesión. Los de Claude Code (los plugins de `memory` y `messages`) no registran un `SessionStart` que lo llame, así que ahí el aviso no sale hasta que alguno lo haga.
- El aviso no actualiza nada ni se puede desactivar. Actualizar es [`episteme update`](#actualizar-episteme).

## Puesta al día de los proyectos

La config de episteme de cada proyecto (hooks, permisos, servidores MCP y plugins) la escribe la CLI y se resincroniza con ella; ya no hay copias de scripts en el proyecto que se queden viejas. `episteme update` (y `add`, que usa el mismo paso, el comando oculto `episteme _activate`) vuelve a escribir los archivos de cada proyecto registrado en esta máquina según la plantilla vigente de cada componente:

- Qué proyectos: los que están en el registro de confianza (`<vault>/.index/trust.json`). Un proyecto cuyo `.episteme/config.toml` ya no existe se olvida (`forgot <ruta>`). Uno sin permiso de lectura se conserva, y el comando termina con código 1 hasta que se arregle. Si `trust.json` o `applied.json` están dañados o no se pueden leer, `update` se detiene antes de instalar nada.
- Qué se reescribe: los mismos archivos que `add` (`.mcp.json`, `.agents/mcp_config.json`, `.agents/hooks.json`, `.github/mcp.json`, `.github/hooks/episteme.json`, `.claude/settings.local.json`), con la plantilla del plugin que Claude Code tiene instalado de cada componente. `<vault>/.index/applied.json` anota cómo estaba cada archivo. Lo que la plantilla nueva ya no trae (permisos, hooks y contenedores que creó la CLI) se quita; lo demás del archivo no se toca, y si nada cambió no se cambia un byte.
- Antes de resincronizar, `update` sube los plugins de Claude Code de la cuenta actual (y de las de `[claude] config_dirs`) a la versión del catálogo (ver [Actualizar y limpiar](instalacion.md#actualizar-y-limpiar)): la plantilla que se fusiona es la del plugin ya subido.
- Qué no hace: no cambia el scope de un componente ya activo (para eso, `episteme remove <c>` y `episteme add <c> --scope …`).
- Si falla un proyecto, `update` nombra cuál (`episteme: could not resync <ruta>`) y sale con 1; los demás se sincronizan igual.

## Actualizar episteme

```sh
episteme update
```

Necesita red y la corre la persona; no es un hook. Qué hace, en orden (el detalle y los casos límite están en [Actualizar y limpiar](instalacion.md#actualizar-y-limpiar)):

1. **Versiones.** Lee los tags finales `vX.Y.Z` de `episteme-cli` y de cada módulo instalado. El minor objetivo es el más alto que tengan todos; si un módulo aún no publicó el minor nuevo, `update` se queda en el común y dice cuál lo frena. Dentro del minor, cada pieza sube a su patch más alto.
2. **Reinstalación.** Con uv, `uv tool install … --no-sources` con la fuente de la CLI y todos los `--with` del receipt; con pipx, `pipx upgrade` y `pipx inject --force`. Con servidores vivos del mismo entorno, con pip, un `.venv` o en Windows, no reinstala: imprime el comando y sale con 1.
3. **Plugins de Claude Code.** Con `claude` en el PATH y si la cuenta tiene el marketplace `episteme`, lo refresca y sube los plugins de los proyectos registrados que no estén en la versión del catálogo, cada uno con su scope. Dice cuáles subió (versión vieja -> nueva), cuáles fallaron y, si cambió alguna versión, que hay que reiniciar Claude Code. Un plugin que no queda en la versión del catálogo cuenta como fallo.
4. **Proyectos.** Resincroniza cada proyecto registrado (ver [Puesta al día de los proyectos](#puesta-al-día-de-los-proyectos)).

Solo toca la cuenta de Claude Code actual (`CLAUDE_CONFIG_DIR`), salvo que `[claude] config_dirs` en `episteme.toml` liste otras: entonces las sube también (ver [Actualizar y limpiar](instalacion.md#actualizar-y-limpiar)).

## Qué ejecuta el hook de un proyecto

Un repo ajeno puede traer su `.episteme/config.toml`, su `.mcp.json` y sus archivos de hooks. `episteme hook` no ejecuta nada de eso:

- **Solo componentes del entry point.** Los componentes se cargan por el grupo de entry points `episteme.hooks` de lo instalado en la máquina. Un proyecto elige cuáles están activos (`components` de su `config.toml`) y, con `<componente>.hooks = false`, apaga los hooks de uno; no puede añadir código.
- **Solo un `config.toml` de confianza.** Sin entrada en `trust.json` (`unknown`) o con el archivo cambiado (`changed`), el hook trata el proyecto como sin componentes: no llama a ninguno. Se confía con `episteme init`.
- **Sin lanzar el servidor del proyecto.** Los componentes leen el vault y el proyecto en el mismo proceso, con el proyecto y el vault del despachador; no lanzan el servidor que diga el `.mcp.json` del proyecto. El vault es `EPISTEME_VAULT` o `~/.episteme`.
- **Mensajes.** La base `messages.db` solo se abre con `[messages] enabled = true`, si el vault es del usuario (en POSIX) y si la base trae las tablas esperadas y ninguna vista, trigger ni tabla virtual; su esquema se lee con `trusted_schema = off`.
- **Contexto.** El texto que entregan a agy y Copilot lleva una línea fija que lo marca como dato, y sin secuencias de escape ni caracteres de control. La comprobación de versión (`git ls-remote`) corre fuera del proyecto, sin leer su `.git/config`.

## Tools quitados

Cinco tools de la 0.42 ya no existen, y el servidor no los reconoce ni avisa de a dónde pasaron: sus funciones son hoy `context(mode="surface"|"constraints")` (`surface` y `constraints`), `read(note, links=…)` (`links`) y `docs(action="status"|"write")` (`docs_status` y `docs_write`, ahora en el servidor `episteme-docs`). Un proyecto con hooks de la 0.42 que aún los llame recibe el error de un tool desconocido; los hooks y los permisos de la 0.42 (`"server": "episteme"`, `mcp__episteme__*`) no los quita `episteme update`: hay que quitarlos a mano, como dice [Migrar](instalacion.md#2-migrar).

El único tool quitado que el servidor `episteme-memory` todavía reconoce es `recall` (`REMOVED_TOOLS` en `episteme-memory/src/episteme_memory/server.py`): pasó a la CLI (`episteme memory recall list|add|remove`). Una llamada a `recall` no ejecuta nada:

- Sin `hook_event` (el agente): un error `not_found: tool "recall" was removed. Use the CLI: "episteme memory recall list|add|remove" instead, and re-run "episteme add memory" to update the project's hooks and permissions.`
- Con `hook_event` (un hook): una respuesta sin error, con el aviso como `additionalContext` (`PreToolUse`, `PostToolUse`, `UserPromptSubmit` y `SessionStart`; en los eventos silenciosos, vacía), que nombra la CLI y pide volver a correr `episteme add memory`. Nunca bloquea.

La llamada a `recall` queda en el registro de actividad con su nombre original.

## Después de compactar o de `/clear`

No hay que hacer nada a mano: los tres hooks de `SessionStart` (`compact|clear`) corren solos, y tras `/compact` o `/clear` el hook propio del plugin `episteme-memory` (`plugin/hooks/extract-wake.py`) despierta al modelo para que lance el extractor (ver [Estado de la sesión](sesion.md)). Tras `/clear`, `SessionEnd` (`clear`) ya anotó el transcript que se cerró. Tras compactar, `SessionStart` llega antes que `PostCompact`: el bloque `<estado-sesion>` del resumen (o el resumen, si no lo traía) se guarda como estado justo después.

| Qué vuelve | De dónde sale |
|---|---|
| El estado de la sesión | Tras una compactación en la que `gate` pidió el bloque, una línea que dice dónde se guarda (su contenido ya está en el resumen), sin extracción. Si no, la nota de `sesiones/<proyecto>/` en uso (sin el resumen, que ya está en el contexto), con la orden de lanzar en segundo plano el agente `episteme-memory:extractor`, que lo pone al día con el transcript (ver [Estado de la sesión](sesion.md)). |
| La referencia al plan (solo tras `/clear`) | Una línea que apunta a la copia del plan de la tarea en `planes/<proyecto>/` (el plan vigente del proceso, el que enlaza el estado o el más reciente del worktree), para leerla con `read`. La copia la guardó el hook `PreToolUse` con matcher `ExitPlanMode`, que responde siempre vacío y nunca frena `ExitPlanMode` (ver [Planes](planes.md)) |
| La bienvenida | Normas, recordatorios y las memorias mejor puntuadas del proyecto. «Para esta sesión» (los recordatorios sin `due`, que se archivan al mostrarse) sale solo en la primera bienvenida de la sesión, nunca en este reenvío |
| «De esta sesión» | Hasta 8 memorias que el agente escribió (`remember`, `revise`) o leyó (`read`) antes, primero las escritas; las que ya salen en la bienvenida no se repiten |

La persona ve en el terminal una línea en verde por cada hook que recuperó algo, por ejemplo `SessionStart:clear says: episteme · contexto recuperado tras /clear: 12 memorias del proyecto y 3 de esta sesión` y `episteme · estado de sesión recuperado: «…»`. Con la variable de entorno `NO_COLOR` en el servidor, el texto sale sin color.

Una sesión nueva (no `--resume`) no recibe nada de esto: su primera bienvenida, en `UserPromptSubmit` con `${cwd}`, añade solo una línea que nombra el estado que dejó otra sesión en la misma carpeta, sin cargarlo; `/episteme-memory:sesion retomar` lo trae.

Límites: el rastro «De esta sesión» vive en el proceso del servidor, así que se pierde al cerrar Claude Code (no al compactar ni con `/clear`). Sin estado de sesión guardado, tras `/clear` vuelven la bienvenida, el rastro y la orden de extracción, no la conversación.

Los nombres de servidor son los de cada componente: en los hooks, `server` es `episteme-memory` o `episteme-messages`, y los tools, `mcp__episteme-<componente>__<tool>`.

Permisos que `add` pone en `.claude/settings.local.json` (los de `base` los escribe el primer `add` y los quita el último `remove`):

| Origen | `allow` | `ask` | `deny` |
| --- | --- | --- | --- |
| `base` (la CLI) | | `Bash(episteme config *)`, `Bash(episteme index *)` | `Read` y `Edit` sobre el vault (`~/.episteme/**`), `Bash(obsidian *)` |
| `memory` | `search`, `read`, `review`, `context`, `session` y `plan` de `episteme-memory` (`context` no es de solo lectura solo porque su primera bienvenida puede correr la mantención; `session` y `plan` los usan los hooks) | `Bash(episteme memory *)` | `Bash(omega *)` |
| `docs` | `mcp__episteme-docs__*` | `Bash(episteme docs *)` | |
| `messages` | `mcp__episteme-messages__hook` | | |

La plantilla de `memory` pone además `"autoMemoryEnabled": false` en `.claude/settings.local.json`: desactiva la memoria automática de Claude Code (`MEMORY.md`) en ese proyecto, que compite con episteme. El script del extractor no necesita regla: lo aprueba el hook `PreToolUse` de `episteme-memory` (ver [Estado de la sesión](sesion.md)). `Edit` ya cubre `Write`. El `deny` de `Read` y `Edit` es una barrera contra el uso accidental, no un aislamiento: no cubre Bash. La mantención de `context` (archivar las memorias vencidas y el backup) solo corre si está activada en el `episteme.toml` del vault. La plantilla de cada componente (`skills/<componente>/settings.json` de su plugin) trae los hooks y los permisos juntos; `add` la fusiona y `remove` la quita.

## Comprobar que los hooks llegan al modelo

Con una copia del vault de prueba, una llamada real a Claude Code confirma que el contexto del hook llega al modelo (el recordatorio vencido del vault de prueba contiene «trigger queries»). Hace falta el componente `memory` instalado en el entorno del repo (como en [Desarrollo](desarrollo.md)) y un clone de `episteme-memory`, de donde sale la plantilla de hooks. En zsh, desde la raíz de este repo, con `MEMORY` la ruta del clone:

```zsh
MEMORY=<ruta del clone de episteme-memory>
W=$(mktemp -d) && cp -r tests/fixtures/vault "$W/vault" && mkdir "$W/work"
print -r -- "{\"mcpServers\":{\"episteme-memory\":{\"command\":\"uv\",\"args\":[\"run\",\"--directory\",\"$PWD\",\"episteme\",\"serve\",\"memory\",\"--vault\",\"$W/vault\",\"--project\",\"fabrik\"],\"env\":{\"EPISTEME_TODAY\":\"2026-10-22\"}}}}" > "$W/mcp.json"
uv run python -c 'import json,sys; d=json.load(open(sys.argv[1], encoding="utf-8")); json.dump({"hooks": d["hooks"]}, open(sys.argv[2], "w", encoding="utf-8"))' "$MEMORY/plugin/skills/memory/settings.json" "$W/settings.json"
(cd "$W/work" && claude -p "Según el contexto que te dio episteme al empezar, ¿cuál es el título del recordatorio vencido? Responde solo con el título, o NINGUNO si no lo ves." --model haiku --settings "$W/settings.json" --mcp-config "$W/mcp.json" --strict-mcp-config --output-format json < /dev/null)
```

El campo `result` debe contener «trigger queries»; «NINGUNO» significa que el hook no llegó (o que el servidor no conectó a tiempo: repite una vez). Con varias cuentas se usa el lanzador de la cuenta (`claude-<cuenta> -p`).
