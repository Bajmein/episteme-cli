# Configuración

[← Volver al README](../README.md)

## Argumentos del servidor

Cada componente tiene su servidor: `episteme serve <componente> [--vault <ruta>] [--project <nombre>]` (`memory`, `docs` o `messages`; `agentic`, `python`, `rust`, `git` y `channel` no tienen). `episteme add` lo registra en `.mcp.json`, `.agents/mcp_config.json` y `.github/mcp.json` con la clave `episteme-<componente>` y `--project` = el `project` del `.episteme/config.toml`.

| Argumento | Qué hace |
| --- | --- |
| `--vault <ruta absoluta>` | Opcional (o la variable `EPISTEME_VAULT`; manda el argumento). Por defecto, `~/.episteme`, que se crea si falta. Una ruta explícita que no es absoluta, no existe o no tiene `episteme.toml` impide arrancar: el servidor sale con código ≠ 0 sin crear nada |
| `--project <nombre>` | Opcional. Proyecto por defecto de `remember`, `context`, `session`, `plan` y `review` |

Variables:

- `EPISTEME_VAULT` elige el vault (la ruta tiene que ser absoluta).
- `EPISTEME_TODAY=AAAA-MM-DD` fija la fecha de hoy (por defecto, la fecha local). Existe para los tests.
- `EPISTEME_ACTIVITY=0` desactiva el registro de actividad (no se crea `activity.db`). Sin registro, `review` marca las memorias viejas solo por antigüedad: no sabe si se leyeron.
- `EPISTEME_UPDATE_HINT`, `EPISTEME_UPDATE_CACHE` y `EPISTEME_UPDATE_REPO` cambian el aviso de versión nueva (ver [Hooks](hooks.md#aviso-de-versión-nueva)).

Cada llamada a un tool deja una fila en `<vault>/.index/activity.db`: tool, hook y sesión, proyecto, argumentos de orientación (consulta, ruta, modo; nunca el cuerpo de las notas ni los mensajes), rutas de las notas que devolvió (en `read`, solo las que abrió: ni las vecinas de `links` ni los enlaces del cuerpo), tamaño de la respuesta, milisegundos, si fue bien y el cliente MCP (`client`: el `clientInfo.name` del `initialize` o, si no lo hubo, del `_meta` de la petición). Cuando la llamada no trae `session`, la sesión sale del `_meta` `antigravity.google/root_conversation_id` (agy). Un `activity.db` del esquema 1 gana la columna `client` sin perder filas. Si un argumento parece una credencial, se guarda `[redacted: <tipo>]` en su lugar (filtro de mejor esfuerzo). Sirve para diagnosticar y como señal de uso. No se borra al reconstruir el índice, y se descartan las filas de más de 180 días.

```sh
sqlite3 <vault>/.index/activity.db "select at, tool, hook_event, ok, ms from calls order by id desc limit 20"
sqlite3 <vault>/.index/activity.db "select tool, count(*) from calls where at >= date('now') group by tool"
```

Cada componente con búsqueda tiene su índice en `<vault>/.index/`: `memory.db` y `docs.db` son cachés que se reconstruyen solas. `messages.db` no es un índice ni una caché: es el almacén de los mensajes entre sesiones, y borrarlo los pierde. El `index.db` de la 0.42 ya no se usa y se borra con `episteme index clean --legacy`. Junto a ellos, `.index/maintenance.db` guarda cuándo corrió cada tarea de mantención y qué cambió (no se reconstruye), y `.index/messages.db` los mensajes entre sesiones de agentes (solo con `[messages] enabled = true`; sesiones, mensajes, entregas y presupuesto anti-bucle; no se reconstruye: si lo borras, pierdes los mensajes, y su esquema solo crece con migraciones aditivas porque varias versiones de episteme comparten `.index/`). En Linux y macOS, `.index/` se crea con permisos 0700 y sus bases con 0600 (en Windows no aplica). Añade `.index/` al `.gitignore` del vault. Dentro está también `.index/docs-inbox/<suite>/`, la bandeja donde `docs_check.py` deja las páginas descargadas hasta que `docs(action="write")` las toma con `body_ref`; no es caché del índice. `revise` toma un bloqueo en `.index/write.lock`, que tampoco es caché.

## Comandos de la CLI

```sh
episteme init [--vault <ruta>] [--global] [--yes]   # crea el vault, enlaza el proyecto y detecta los clientes
episteme add [memory|docs|messages|agentic|python|rust|git|channel] [--scope local|project] [--client claude|agy|copilot]   # instala el módulo y lo activa en el proyecto
episteme remove <componente> [--uninstall]   # lo desactiva en el proyecto
episteme update                           # sube la CLI, los módulos y los plugins de Claude Code, y resincroniza los proyectos
episteme status [--vault <ruta>]          # vault, clientes y config del proyecto
episteme status --component <c> [--quiet]  # ¿está instalado? sale con 0 o con 1
episteme index clean --legacy [--yes]     # borra el .index/index.db de la 0.42
episteme config get <clave> [--local]     # lee un ajuste
episteme config set <clave> <valor> [--local] [--yes]
episteme config add <clave> <elemento> [--local] [--yes]   # añade a una lista, sin duplicar
```

- `init` crea `~/.episteme` (o `--vault` / `EPISTEME_VAULT`, ruta absoluta) con permisos 0700 y un `episteme.toml` de partida; una carpeta que ya existe sin `episteme.toml` (p. ej. solo con `.index/`) se completa, y un `episteme.toml` existente no se toca. `episteme serve` hace lo mismo con el vault por defecto. Detecta `claude`, `agy` y `copilot` en el `PATH` (en ese orden) pero no instala ni registra nada: eso es de `episteme add`. `status` y `config` nunca crean el vault.
- **`init` en un proyecto.** Además del vault, enlaza el proyecto: crea `<proyecto>/.episteme/config.toml` si falta (con `project` = nombre de la carpeta y `components = []`) o valida el que hay, lo registra en `trust.json` e informa de los componentes que declara y no están instalados, con la sugerencia `episteme add <componente>`. No instala ni registra nada. La carpeta del proyecto es la que ya tiene un `.episteme/config.toml` (de aquí hacia arriba, sin pasar de la raíz del repo git), si no la raíz git y, si tampoco, el directorio actual. Un repo dentro de una carpeta con su propia config recibe la suya, y `init` avisa de que deja la otra intacta; `add` y `config --local` al escribir hacen lo mismo. Un worktree o un submódulo (su `.git` es un archivo) usa la del repo que lo contiene. Un `.episteme/` sin permiso de acceso cuenta como el del proyecto hasta esa raíz (sin git, solo en el directorio actual), y el comando da el motivo en vez de crear otro. Un `config.toml` que esta máquina no escribió (por ejemplo, de un clon) se muestra y pide confirmación antes de registrarlo; sin terminal sale con código 1, salvo con `--yes`. `init --global` solo prepara el vault y detecta los clientes, sin tocar ningún proyecto.
- **Global (por defecto).** La clave es `<tabla>.<clave>` del `episteme.toml` del vault (`backup.keep`, `messages.enabled`, `zones.docs.mode`…). Tablas admitidas: `zones`, `session`, `maintenance`, `backup`, `plans`, `recall`, `messages`, `claude`, `memory`, `docs`, `agentic`, `python`, `rust`, `git` y `channel`. El texto nuevo pasa por el mismo `load_config` que usa el servidor antes de escribir: si lo rechaza (o el destino del backup cae dentro del vault), el archivo queda intacto y sale con código 1. Se escribe con un archivo temporal y `os.replace`, conserva el modo y no toca el resto del archivo (comentarios incluidos). Las tablas `[memory]`, `[docs]`, `[agentic]`, `[python]`, `[rust]`, `[git]` y `[channel]` las valida cada componente; hoy no se les exige ninguna clave.
- **Proyecto (`--local`).** `<proyecto>/.episteme/config.toml` (se busca desde el directorio actual hacia arriba, y para escribir no se pasa de la raíz git; si no existe, se crea en la raíz git o en el directorio actual). Solo admite una lista cerrada de claves: `project` (nombre de hasta 64 caracteres: letras, dígitos, `.`, `_`, `-`), `clients` (`claude`, `agy`, `copilot`), `components` (`memory`, `docs`, `messages`, `agentic`, `python`, `rust`, `git`, `channel`) y `<componente>.hooks` (`true`/`false`). Zonas, rutas, `private`, `isolated` y el destino del backup solo van en la global. Cada componente valida su tabla y no mira las ajenas; lo que está fuera de la lista no se aplica (`status` lo nombra).
- **Confianza.** Un repo ajeno puede traer su `.episteme/`, así que el archivo solo se aplica si esta máquina lo escribió o lo confirmaste. El registro está en `<vault>/.index/trust.json` (0600): la ruta absoluta del proyecto y el SHA-256 del `config.toml`. Un archivo sin entrada (`unknown`) o cambiado desde entonces (`changed`) no se lee ni se escribe sin confirmar: con terminal, `episteme config` muestra lo que fijaría y pregunta; sin terminal, sale con código 1 sin aplicar nada (`--yes` en `set` y `add` confirma por adelantado). Lo que escribe la CLI se registra al momento. Perder `trust.json` solo obliga a confirmar otra vez; si existe pero está dañado o no se puede leer, los comandos se detienen y dan el motivo, sin reescribirlo: se restaura, o se borra para empezar de cero.
- **Valores.** `set` lee el valor como TOML (`true`, `7`, `["a"]`, `"texto"`); si no es TOML válido, lo toma como texto.
- **El agente.** Puede usar `episteme config` solo con aprobación: va con `Bash(episteme config *)` en `ask`, nunca en `allow`.

## `episteme.toml`

Marca la carpeta como vault y declara las zonas:

```toml
[zones."docs/claude-code"]
mode = "read-only"

[zones."memory"]
mode = "memory"        # escritura solo vía remember/revise, con validación del esquema

[zones."plans"]
mode = "read-write"    # revise puede editar; no hay tools para crear ni borrar

[zones."docs/mise"]
mode = "docs"          # suite de documentación: solo docs(action="write") escribe (ver documentacion.md)

[zones."sesiones"]
mode = "session"       # estado de la sesión: solo el tool session escribe; se añade si no se declara

[zones."planes"]
mode = "plan"          # copias de los planes: solo el tool plan escribe; se añade si no se declara

[session]                     # opcional; estos son los valores por defecto
extract = true                # orden de extracción tras /clear, compact sin gate y al retomar
compact_state = true          # el resumen de compactación escribe el estado de la sesión
archive_days = 7              # días sin guardar antes de archivar el estado
nudge_every = 0               # mensajes sin guardar antes del aviso (0: apagado)

[plans]                       # opcional; este es el valor por defecto
archive_days = 7              # días sin guardar antes de archivar la copia de un plan

[recall]                      # opcional; sin groups, el recall busca en el proyecto y en _shared
groups = [["empresa", "filial-norte", "filial-sur"]]   # proyectos hermanos: cada uno ve las memorias de los otros
ignore = ["revisa", "encargo"]   # palabras que el recall no usa (una palabra por entrada)
private = ["perfiles"]           # proyectos que no pueden entrar en ningún grupo (solo a mano)

[maintenance]            # opcional; estos son los valores por defecto
every_days = 1           # periodo mínimo entre ejecuciones de cada tarea
notify = true            # avisa de los pendientes de review
archive_expired = false  # archiva las memorias con valid_until pasado

[backup]                 # opcional; sin dir no hay backup
dir = '/ruta/absoluta/fuera/del/vault'   # entre comillas simples, también en Windows
keep = 14                # copias que se conservan (entra también .index/messages.db, si existe)

[messages]               # opcional; sin esta sección (o con enabled = false) no hay mensajería
enabled = false          # true activa la mensajería entre sesiones de agentes
projects = []            # proyectos que participan; vacío = todos
isolated = []            # prefijos de cliente aislados, p. ej. ["claude-work"]
expire_hours = 24        # una entrega sin leer vence a las N horas (entero >= 1)
agy_wait_seconds = 0     # segundos que el Stop de agy espera mensajes; 0 = no espera; máximo 840

[claude]                 # opcional; solo global (no va en la config de un proyecto)
config_dirs = []         # carpetas de otras cuentas de Claude Code que `episteme update` también sube
                         # p. ej. ["~/.claude", "~/.claude-work"]
```

- `[maintenance]`, `[backup]`, `[session]`, `[plans]` y `[recall]` rechazan claves desconocidas. `every_days`, `keep` y `archive_days` son enteros >= 1 y `nudge_every`, un entero >= 0; `notify`, `archive_expired`, `extract` y `compact_state`, booleanos (`block_manual_compact` ya no existe desde 0.19: bórrala si sigue ahí); `[backup]` exige un `dir` absoluto fuera del vault. `[recall] groups` es una lista de grupos de 2 proyectos o más (textos no vacíos, sin `_shared`, que siempre entra); si un proyecto está en varios grupos, ve la unión. `[recall] ignore` es una lista de palabras sueltas (las tildes y mayúsculas no importan; «wp-connector» son dos palabras y no vale). `[recall] private` es una lista de proyectos que no pueden entrar en ningún grupo (por ejemplo, uno con datos confidenciales): un grupo que nombra uno impide arrancar.
- `[claude]` rechaza claves desconocidas. `config_dirs` es una lista de textos no vacíos con la carpeta de config de cada cuenta de Claude Code (la que su lanzador pone en `CLAUDE_CONFIG_DIR`; la de la cuenta por defecto es `~/.claude`). `~` se expande y la ruta resultante tiene que ser absoluta; si no, `episteme.toml` es inválido. Vacía (el defecto), `episteme update` solo toca la cuenta actual. Se cambia con `episteme config add claude.config_dirs <ruta>`. Qué hace con ella: [Actualizar y limpiar](instalacion.md#actualizar-y-limpiar).
- `[messages]` rechaza claves desconocidas. `enabled` es un booleano; `projects` e `isolated`, listas de textos no vacíos; `expire_hours`, un entero >= 1; `agy_wait_seconds`, un entero entre 0 y 840 (el hook de agy caduca a los 900 s): con 0, el defecto, agy recibe los mensajes al empezar cada llamada al modelo (`PreInvocation`) y al terminar el turno; con un valor mayor, su `Stop` espera ese tiempo a que llegue uno y lo despierta estando ocioso. **Costo:** mientras el `Stop` espera, agy retiene los prompts que escribas (también con alt+m) hasta que la espera termina, así que cada prompt puede tardar hasta ese número de segundos. Sin `enabled = true` no hay mensajes. Un cliente de `isolated` (`claude-<cuenta>`, `agy` o `copilot`) solo habla con su mismo cliente, en los dos sentidos; `projects` limita los proyectos destino. La base `.index/messages.db` guarda sesiones, mensajes y entregas: los mensajes y sesiones de más de 90 días se borran al abrirla.
- Con `[recall] groups`, el recall por mensaje busca en el proyecto, en los otros proyectos de su grupo y en `_shared`, y mide en todo ese alcance qué palabras son poco frecuentes. De los otros proyectos entran como mucho 2 de las 5 memorias, con el proyecto en su línea (`- [decision p4 · filial-norte] …`). La bienvenida, `task` y `surface` no usan los grupos. `episteme memory recall list|add|remove` (de `episteme-memory`) lista y cambia `groups` sin editar el archivo a mano: conserva el resto, rechaza los proyectos de `private` y nunca cambia esa lista, que solo edita la persona. El comando corre en su propio proceso y escribe `episteme.toml` bajo el bloqueo del vault; un servidor ya abierto no vuelve a leer el archivo (`Vault` lo carga al arrancar, `episteme/core/vault.py`), así que el cambio vale en las sesiones que se abran después, y en las que ya estaban abiertas, al reiniciar su servidor.
- Con `[recall] ignore`, el recall por mensaje no usa esas palabras, ni del mensaje ni de la respuesta anterior del agente. La lista la propone `uv run scripts/measure_prompt_recall.py --vault … --suggest` (en `episteme-memory`) (ver [Desarrollo](desarrollo.md#medir-qué-trae-el-recall-por-mensaje)). Vale desde la sesión siguiente, porque `episteme.toml` se lee al arrancar.
- `mode` es `read-only`, `read-write`, `memory`, `docs`, `session` o `plan`. Un valor distinto o una zona repetida impiden arrancar.
- Una zona `docs` es una suite de documentación de terceros: solo la cambia `docs(action="write")`, y `episteme docs remove <suite>` (de la CLI) la quita entera moviéndola a `.index/trash/`; la skill `/episteme-docs:docs`, del plugin `episteme-docs`, es la que las pone al día; el servidor `episteme-docs` registra siempre el tool `docs` (el plugin deja `mcp__episteme-docs__*` en `allow`, así que no pide permiso), y cambiar las zonas pide reiniciar el servidor; `episteme-memory` no sirve las zonas `docs`: `revise` y `read` sobre una nota de una suite responden `not_found` («… which this server does not serve. Use the server of that zone.»), `review` y `search` con `zone="docs/…"` responden `invalid_argument: unknown zone`, y `remember` solo crea memorias en la zona `memory`; el backup no la incluye, porque las páginas se pueden volver a bajar. Ver [Suites de documentación](documentacion.md).
- Una zona `session` guarda el estado de la sesión: solo la cambia el tool `session`; `revise` responde `read_only_zone`, `remember` no escribe ahí (solo crea en la zona `memory`) y `review` la trata como de solo lectura. Si `episteme.toml` no declara ninguna, se añade `sesiones` con ese modo (declarar `sesiones` con otro modo impide arrancar). A diferencia de `docs`, entra en el backup. Ver [Estado de la sesión](sesion.md).
- Una zona `plan` guarda las copias de los planes de plan mode: solo la cambia el tool `plan`; `revise` responde `read_only_zone`, `remember` no escribe ahí (solo crea en la zona `memory`) y `review` la trata como de solo lectura. Si `episteme.toml` no declara ninguna, se añade `planes` con ese modo (declarar `planes` con otro modo impide arrancar). Entra en el backup. No tiene que ver con una zona `read-write` llamada `plans`. Ver [Planes](planes.md).
- Una tabla `[checkpoint]` de versiones anteriores se ignora: el tool `checkpoint` ya no existe.
- Lo que no está en ninguna zona es de solo lectura. Si dos zonas se anidan, manda la más específica.
- Se ignoran `.obsidian/`, `.index/`, `.git/`, toda carpeta que empiece por `.` y los archivos que no son `.md`.
- Toda ruta se confina al vault: se rechazan `..`, las rutas absolutas y los symlinks que salen (`outside_vault`).
- **Nombres que Windows no admite.** En todas las plataformas, para que el vault sea el mismo en todas, se rechazan (`invalid_argument`) las rutas con un componente que sea un nombre de dispositivo (`CON`, `PRN`, `AUX`, `NUL`, `COM1`-`COM9`, `LPT1`-`LPT9`, en cualquier caja y con o sin extensión: `con.md`), que lleve `:` o que termine en punto o espacio. Lo mismo vale para los nombres de zona de `episteme.toml`, de proyecto (`project`, grupos de `[recall]`) y de slug de `plan`. Una nota que ya existía con uno de esos nombres deja de leerse con `read` y el índice la salta: renómbrala a mano, fuera de episteme (por ejemplo en Obsidian), y episteme la recoge en la siguiente reconstrucción del índice.
- `~/.episteme` y las carpetas que episteme crea (la bandeja `.index/docs-inbox/`, las copias de `[backup]`) se crean con permisos 0700 en Linux y macOS, y `episteme.toml` nuevo con 0600; lo que ya existe no se cambia.
- `episteme docs remove` rechaza una suite que sea un symlink o esté dentro de uno, no solo la carpeta final.
- Cada entrada de `files` de una memoria admite hasta 512 caracteres.
