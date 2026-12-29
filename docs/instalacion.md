# Instalación

[← Volver al README](../README.md)

episteme se instala en dos pasos: la CLI `episteme` (una vez por máquina) y, en cada proyecto, los componentes que quieras (`memory`, `docs`, `messages`, `agentic`, `python`, `rust`, `git`, `channel`). `memory`, `docs` y `messages` son un servidor MCP (`episteme serve <componente>`) y, para Claude Code, un plugin del marketplace `episteme`; los otros cinco son solo un plugin de skills. Qué hace cada uno está en [Los componentes](#los-componentes). Para venir de la 0.42 (el paquete `episteme-memory`), ve a [Pasar de la 0.42 a la 0.43 y volver](#pasar-de-la-042-a-la-043-y-volver).

## Requisitos

- [uv](https://docs.astral.sh/uv/). Si falta Python 3.14 o superior, uv lo consigue. Con [pipx](https://pipx.pypa.io/) también funciona, pero uv es lo previsto.
- git, para bajar la CLI y los módulos desde GitHub.
- Al menos un cliente: `claude` (Claude Code), `agy` o `copilot` (Copilot CLI). `episteme init` dice cuáles encuentra en el `PATH`.
- **Acceso a los repos de los módulos.** `episteme-cli` es público. `episteme-memory`, `episteme-docs`, `episteme-messages`, `episteme-agentic` (que da los plugins de `agentic`, `python`, `rust` y `git`), `episteme-channel` y `episteme-marketplace` son **privados**: `episteme add` y `episteme update` necesitan una **clave SSH** dada de alta en GitHub, con acceso y utilizable sin preguntar (en el agente o sin contraseña). Un helper de credenciales para HTTPS no basta: episteme consulta los tags sin la config de git de la persona. Si la CLI vino por HTTPS, prueba primero HTTPS y, si el repo no responde, SSH. Si instalas la CLI por SSH, los módulos también se bajan por SSH. `episteme-cli` todavía no está en PyPI: no hay `uv tool install episteme-cli`.

## Linux y macOS

```sh
uv tool install git+https://github.com/Bajmein/episteme-cli@v0.43.13   # la CLI, una vez por máquina
cd <tu proyecto>
episteme init          # crea el vault (~/.episteme) y enlaza el proyecto: .episteme/config.toml
episteme add memory    # instala el módulo, registra su MCP y sus hooks y, para Claude Code, instala el plugin
```

Con SSH, usa `git+ssh://git@github.com/Bajmein/episteme-cli@v0.43.13` en la primera línea. `episteme add docs`, `episteme add messages`, `episteme add agentic`, `episteme add python`, `episteme add rust`, `episteme add git` y `episteme add channel` suman los demás; sin argumento, `add` instala los que el proyecto ya declara en su `.episteme/config.toml` (pide confirmación en una terminal).

`add` escribe, para cada cliente que encuentra en la máquina (o solo el de `--client claude|agy|copilot`), el servidor `episteme-<componente>` (`.mcp.json`, `.agents/mcp_config.json`, `.github/mcp.json`), los hooks y los permisos; el detalle y cómo se deshace está en [Añadir y quitar componentes](#añadir-y-quitar-componentes). Para Claude Code, además, añade el marketplace `episteme` (`Bajmein/episteme-marketplace`) e instala el plugin `episteme-<componente>@episteme` con scope `local` (o `project`, con `--scope project`). Los archivos de Claude Code quedan en `.claude/settings.local.json` y el `.mcp.json` en la raíz: no los versiones si el proyecto es compartido.

El vault por defecto es `~/.episteme`; `--vault` (en `init`, `config` y `status`) o la variable `EPISTEME_VAULT` aceptan otra ruta absoluta; `add` no tiene `--vault`, solo toma la variable. Con `messages`, `add` pregunta si activar la mensajería entre sesiones (`[messages] enabled`); sin terminal, se activa con `episteme config set messages.enabled true`.

## Windows

Requiere [uv](https://docs.astral.sh/uv/) y [Git for Windows](https://git-scm.com/download/win) (Claude Code ya lo pide):

```powershell
winget install --id=astral-sh.uv -e
uv tool install git+https://github.com/Bajmein/episteme-cli@v0.43.13
cd <tu proyecto>
episteme init
episteme add memory
```

En Windows `episteme` **no reinstala nada por su cuenta**: `add` y `update` solo imprimen el comando de `uv tool install … --with …` que instala o sube el módulo, y lo corres tú con tus sesiones cerradas; después repites `episteme add <componente>`, que ya escribe los archivos del proyecto y el plugin. El vault por defecto es `%USERPROFILE%\.episteme`; `--vault` (en `init`, `config` y `status`) o `EPISTEME_VAULT` aceptan una ruta absoluta de Windows. Dentro de WSL, sigue la instalación de Linux.

## Después de instalar

1. `episteme status` muestra el vault, los clientes que encontró y los componentes del proyecto; `claude mcp list` (o `/mcp` dentro de Claude Code) muestra `episteme-memory` conectado. Una sesión abierta antes de `add` no ve los tools hasta reiniciar Claude Code.
2. Abre Claude Code en el proyecto: la primera bienvenida (`episteme · memoria de <proyecto>`) confirma que los hooks llegan.
3. Recomendado: añade al `CLAUDE.md` del proyecto «Vault `episteme`: solo los tools MCP de episteme; ni Bash, ni Read/Edit/Write sobre el vault. Si los tools `mcp__episteme-memory__*` salen como diferidos, cárgalos con ToolSearch antes de usarlos; si no aparecen ni diferidos, dilo antes de seguir.» Además, la plantilla de `memory` pone `"autoMemoryEnabled": false` en `.claude/settings.local.json`: desactiva la memoria automática de Claude Code en ese proyecto. Los permisos que `add` pone (`deny` de `Read` y `Edit` sobre el vault y de `Bash(obsidian *)`; `ask` de `Bash(episteme config *)` y `Bash(episteme index *)`) refuerzan lo mismo, pero no aíslan: no cubren Bash.

## Los componentes

| Componente | Qué trae | Plugin de Claude Code | Repo |
| --- | --- | --- | --- |
| `memory` | Memorias, estado de la sesión y planes; tools `search`, `read`, `remember`, `revise`, `review`, `context`, `session`, `plan` | `episteme-memory@episteme`: `/episteme-memory:sesion`, `:mantencion`, `:reminder` y el agente `episteme-memory:extractor` | `Bajmein/episteme-memory` |
| `docs` | Suites de documentación de terceros; tools `search`, `read` y `docs` | `episteme-docs@episteme`: `/episteme-docs:docs` | `Bajmein/episteme-docs` |
| `messages` | Mensajes entre sesiones de agentes; tools `messages` y `hook` | `episteme-messages@episteme`: `/episteme-messages:messages` y los hooks que despiertan a Claude ocioso | `Bajmein/episteme-messages` |
| `agentic` | Skills y agentes para trabajar con varios agentes y dar forma al proyecto (`agentic-boost`, `agentic-goal`, `agentic-loop`, `agentic-run-workflow`, `agentic-swarm`, `agentic-teamwork`, `agentic-scaffold`, `agentic-serena`; agentes `investigador` y `verificador`); sin servidor MCP ni paquete Python | `episteme-agentic@episteme` | `Bajmein/episteme-agentic` |
| `python` | 12 skills para escribir Python; sin servidor MCP ni paquete Python | `episteme-python@episteme` | `Bajmein/episteme-agentic` |
| `rust` | 14 skills para escribir Rust; sin servidor MCP ni paquete Python | `episteme-rust@episteme` | `Bajmein/episteme-agentic` |
| `git` | Skills de commits, PR y publicación (`git-commit`, `git-convenciones`, `git-pr-watch`, `git-publish`; agente `release`); sin servidor MCP ni paquete Python | `episteme-git@episteme` | `Bajmein/episteme-agentic` |
| `channel` | La skill `/episteme-channel:toggle`, que enciende o apaga los avisos y preguntas por Discord en toda la máquina; sin servidor MCP. El comando `episteme-channel` no lo instala `add`: se instala aparte y necesita un bot tuyo (ver su README) | `episteme-channel@episteme` | `Bajmein/episteme-channel` |

Las skills de `agentic`, `python`, `rust` y `git` se llaman `/episteme-agentic:<grupo>-<skill>`: por ejemplo, `/episteme-agentic:python-typing` o `/episteme-agentic:git-commit`.

Los servidores se llaman `episteme-<componente>` y sus tools, en Claude Code, `mcp__episteme-<componente>__<tool>`. agy y Copilot CLI reciben el MCP y los hooks (`episteme hook`), no los plugins ni las skills. `add`, `remove` y `update` tratan igual a los cinco plugins de skills: instalan solo el plugin, sin `.mcp.json`, sin agy ni Copilot CLI, sin paquete y sin consultar tags. El detalle de `agentic-scaffold` (crear y auditar `README.md`, `CLAUDE.md`, `.github/` y los módulos locales) y de las demás skills está en el repo de `episteme-agentic`.

Cada plugin trae sus hooks `command` y la plantilla de `settings.json` que `add` fusiona en el proyecto (los hooks `mcp_tool` y los permisos de `memory`, `docs` y `messages`; ver [Hooks](hooks.md)). El plugin sigue a la versión del módulo. `episteme update` también sube los plugins ya instalados (ver [Actualizar](#actualizar-y-limpiar)); tras subirlos, reinicia Claude Code (o `/reload-plugins`). Para desarrollar las skills desde un clone, `claude --plugin-dir <clone>/plugin` (en `episteme-agentic`, `--plugin-dir <clone>/<grupo>`: cada grupo es un plugin en su carpeta) carga los archivos en su sitio para una sesión.

## Avisos de agy y Copilot CLI

- **agy: config global que tapa o duplica.** Si `~/.gemini/config/mcp_config.json` define un servidor `episteme`, agy usa ese y no el del proyecto; y un hook `episteme` en `~/.gemini/config/hooks.json` duplicaría la bienvenida. Quita los dos si existen (suelen venir de la 0.42).
- **agy: respuestas largas.** Las respuestas de más de ~10 KB llegan truncadas, así que conviene pedir lecturas acotadas (`read` con `heading` o `lines`).
- **Copilot CLI: un solo archivo MCP.** Copilot lee el `.mcp.json` **o** el `.github/mcp.json` de la raíz, nunca los dos: si la raíz tiene un `.mcp.json` (por ejemplo, para otro MCP), Copilot ignora `.github/mcp.json`, donde `add` escribe su entrada.
- **Copilot CLI: aviso esperado.** Copilot también lee `.claude/settings.local.json` y `.claude/settings.json` como «repository settings». Si tienen hooks de Claude Code de tipo `mcp_tool`, Copilot descarta ese archivo entero con `Invalid hook type`, porque no tiene `mcp_tool`. Los hooks de Claude Code siguen igual y Copilot usa los suyos de `.github/hooks/`.

Son comportamientos de esos clientes tal como los anotó la 0.42; no se vuelven a comprobar aquí.

## Añadir y quitar componentes

`episteme add <componente>` instala el módulo en el entorno de la CLI y lo activa en el proyecto; `episteme remove <componente> [--uninstall]` lo desactiva. Con `--uninstall`, además desinstala el módulo, salvo que otro proyecto registrado lo siga activando en su `config.toml`, no se pueda leer su config, o conserve lo que `add` escribió en sus clientes (según `applied.json`, aunque su config ya no lo nombre): entonces avisa y lo deja instalado.

- **Gestor.** Se detecta por `sys.prefix`: con `uv-receipt.toml`, uv (se repiten la fuente de la CLI, `--python`, las opciones y todos los `--with`; una clave desconocida del receipt hace que solo se imprima el comando); con `pipx_metadata.json`, `pipx inject`/`uninject`; en otro caso (pip, un `.venv`) y en Windows, solo se imprime el comando. No reinstala si hay servidores vivos del mismo entorno.
- **Versión.** El tag más alto `vX.Y.Z` (solo finales) del minor de la CLI, en `https://github.com/Bajmein/episteme-<c>` (por SSH si la CLI vino por SSH o si HTTPS no responde). `--source <url-git>` cambia el repo y solo sirve para pruebas; es la única forma de usar `file://`.
- **Qué escribe** (todo queda registrado en `<vault>/.index/applied.json`, para que `remove` lo deshaga): `.mcp.json`, `.agents/mcp_config.json` y `.github/mcp.json` (clave `episteme-<c>`; en agy, con `tools.<tool>.eager` en los de uso diario de memory y messages, que si no solo aparecen al buscarlos); en `.claude/settings.local.json`, el bloque `base` de la CLI (lo escribe el primer `add` y lo quita el último `remove`) y la plantilla `skills/<c>/settings.json` del plugin que Claude Code instaló; y, en agy y Copilot, una sola entrada de hooks `episteme` (`.agents/hooks.json`, `.github/hooks/episteme.json`) que llama a `episteme hook`. `agentic`, `python`, `rust`, `git` y `channel` no tienen servidor ni hooks que `add` escriba en el proyecto (el de `agentic` viene en su plugin): `add <componente>` instala el plugin, lo anota en `.episteme/config.toml` y escribe también el bloque `base` de `.claude/settings.local.json`.
- **Scope.** `--scope` es `local` (por defecto) o `project`. Un componente ya activo conserva el suyo al repetir `add` o resincronizar; pedir otro falla y pide `episteme remove <c>` antes. Resincronizar quita lo que la plantilla nueva ya no trae (permisos, hooks y contenedores que creó la CLI) y no cambia un byte si nada cambió.
- **Marketplace.** Antes de instalar el plugin se asegura el marketplace `episteme` (`Bajmein/episteme-marketplace`) si Claude Code no tiene uno con ese nombre; para pruebas basta añadir uno local con ese nombre en un `CLAUDE_CONFIG_DIR` desechable.
- **Límite.** `remove` devuelve los mismos bytes: `add` anota cómo estaba cada archivo (sangría, saltos de línea, JSON en una línea, vacío o sin salto final) y lo escribe igual. Si falta `applied.json`, `remove` no borra nada que no pueda probar que escribió; si está dañado o no se puede leer, `add`, `remove` y `update` se detienen antes de cambiar nada.
- **Sin terminal.** `add` sin argumento y la pregunta de `messages` piden una terminal; un `config.toml` ajeno se confía antes con `episteme init --yes`, y `[messages] enabled` se cambia con `episteme config set messages.enabled true`. El vault se toma de `EPISTEME_VAULT`.

## Salida en la terminal

En una terminal, los comandos de `episteme` usan colores (verde, hecho; amarillo, aviso; rojo, error) y muestran un spinner mientras leen tags, instalan con uv o pipx, o llaman a `claude`. La salida de uv y pipx solo se muestra, entera, si fallan.

Por una tubería, en CI, desde un agente, con `NO_COLOR` o con `TERM=dumb`, el texto es el mismo, sin colores ni spinner. Los errores van siempre a stderr. `episteme config get` y el JSON de `episteme memory recall` y `episteme docs remove` nunca llevan color. `episteme serve` y `episteme hook` tampoco: su salida es un protocolo. La ayuda (`--help`) y los errores de uso (una opción que no existe) los escribe Typer con sus propias reglas de color.

## Actualizar y limpiar

`episteme update` sube la CLI y cada módulo instalado, sube los plugins de Claude Code y vuelve a sincronizar los proyectos registrados en esta máquina (`episteme _activate`, el mismo paso que `add`).

- **Versión.** Solo cuentan los tags finales `vX.Y.Z`. El minor objetivo es el más alto que tengan la CLI y todos los módulos instalados: si un módulo todavía no publicó el minor nuevo, `update` se queda en el minor común y dice qué módulo lo frena. Dentro del minor, cada pieza sube a su patch más alto. Con todo al día, no reinstala nada: solo revisa los plugins y resincroniza.
- **Cómo.** Igual que `add`: `uv tool install --no-sources` con la fuente de la CLI y todos los `--with` del receipt (sin las fuentes de desarrollo de `[tool.uv.sources]` de cada módulo), o `pipx upgrade` y `pipx inject --force`; con pip, un `.venv` o Windows solo imprime el comando. No reinstala si hay servidores vivos del mismo entorno, ni ante un receipt con claves desconocidas.
- **pipx.** `pipx upgrade` no sube una CLI instalada fijada a un tag, y `update` no se probó con pipx. Con pipx, reinstala con el tag nuevo: `pipx install --force 'git+https://github.com/Bajmein/episteme-cli@<tag>'`.
- **Fuentes `file://`.** Solo se aceptan si ya estaban así en el receipt (puestas por `add --source`); `update` no tiene opción para cambiar de fuente y avisa de cada una que no sea GitHub.
- **Plugins de Claude Code.** Si `claude` está en el PATH, `update` corre una vez `claude plugin marketplace update episteme` y, en cada proyecto registrado, `claude plugin update episteme-<componente>@episteme --scope <el del plugin>` de los que no estén en la versión del catálogo (también `agentic`, `python`, `rust`, `git` y `channel`, que son solo un plugin). Lo hace con todo al día y antes de resincronizar, porque la resincronización fusiona la plantilla de `settings.json` del plugin ya instalado. Si la cuenta no tiene el marketplace `episteme`, no hay nada que subir y no es un fallo. Dice qué plugins subió (versión vieja -> nueva, con el proyecto), cuáles fallaron y, si cambió alguna versión, que hay que reiniciar Claude Code; un plugin que tras actualizar no queda en la versión del catálogo cuenta como fallo. Un fallo no frena a los demás plugins ni la resincronización, y al final `update` sale con código 1. Sin `[claude] config_dirs` solo toca la cuenta actual (`CLAUDE_CONFIG_DIR`, o `~/.claude`). Con esa lista en el `episteme.toml` del vault (ver [`episteme.toml`](configuracion.md#epistemetoml)), recorre primero la cuenta actual (aunque no esté en la lista, porque la resincronización fusiona la plantilla de su plugin) y luego las de la lista, sin repetir ninguna. De cada cuenta toma los plugins `*@episteme` de su `plugins/installed_plugins.json`, con su scope, y se salta los de un proyecto cuya carpeta ya no existe. `claude` corre en cada cuenta con su `CLAUDE_CONFIG_DIR` (sin él en la cuenta por defecto, `~/.claude`) y sin `CLAUDE_CODE_OAUTH_TOKEN` ni `ANTHROPIC_API_KEY`; la cuenta actual lo recibe todo como está. La salida marca cada línea con `[<carpeta>]` y el aviso de reiniciar sale una vez. Una cuenta que falla (la carpeta no existe, `claude` falla o el JSON no se lee) se nombra, no frena a las demás ni la resincronización, y `update` sale con 1; una sin el marketplace `episteme` no es un fallo. Un `episteme.toml` inválido detiene el comando antes de instalar nada. Sin `claude` en el PATH, no lo intenta.
- **Aviso.** Al abrir una sesión en agy o Copilot CLI (en Claude Code, por ahora no sale), el hook avisa si hay un tag nuevo de `episteme-cli` en GitHub y sugiere `episteme update` (ver [Aviso de versión nueva](hooks.md#aviso-de-versión-nueva)).
- **Código de salida.** 0 si todo salió bien; 1 si no reinstaló (servidores vivos, repo inalcanzable o comando solo impreso), si falló la actualización de un plugin de Claude Code (o del marketplace) o si falló la resincronización de algún proyecto; cada fallo se nombra.

`episteme index clean --legacy` borra el `.index/index.db` de la v0.42 (y sus `-wal`, `-shm` y `-journal`), que los servidores nuevos ya no usan: cada componente con búsqueda tiene su índice (`memory.db` y `docs.db`, que se reconstruyen solos; `messages.db` no es un índice, es el almacén de los mensajes, y no se borra). Pide confirmación en una terminal (`--yes` la omite; sin terminal y sin `--yes` sale con 1). Si todavía usas `episteme-memory` 0.42, lo reconstruye en su próximo arranque. No toca nada más del vault.

El respaldo en `episteme-memory==0.42.0` sigue funcionando sobre un vault que ya usaron los servidores nuevos: `tests/test_compat_042.py` lo comprueba (instala ambos con `uv tool install` aparte; necesita `EPISTEME_MODULE_REPOS`, la carpeta con los clones de `episteme-memory`, `episteme-docs` y `episteme-messages`).

## Pasar de la 0.42 a la 0.43 y volver

La 0.42 (`episteme-memory`) y la 0.43 (`episteme-cli`) instalan el mismo binario, `episteme`: no conviven, se cambia una por otra. Para volver a la 0.42 hacen falta los respaldos hechos **antes** de migrar.

### 1. Respaldos

`<fecha>` es la misma en todos (por ejemplo `2026-12-21`). Haz **todos** los respaldos antes de migrar la primera cuenta.

Por cada cuenta de Claude Code. En una cuenta con `CLAUDE_CONFIG_DIR`, defínela. En la cuenta por defecto, no la definas:

```sh
F=<fecha>
if [ -n "$CLAUDE_CONFIG_DIR" ]; then C=$CLAUDE_CONFIG_DIR; J=$C/.claude.json; else C=$HOME/.claude; J=$HOME/.claude.json; fi
for f in "$J" "$C/settings.json" "$C/plugins/installed_plugins.json" "$C/plugins/known_marketplaces.json"; do
  [ -e "$f" ] && cp -aL "$f" "$f.bak-episteme-$F"
done
```

Por cada proyecto, desde su raíz:

```sh
F=<fecha>
for p in .mcp.json .claude/settings.json .claude/settings.local.json .agents .github/mcp.json .github/hooks .github/instructions; do
  [ -e "$p" ] && cp -a "$p" "$p.bak-episteme-$F"
done
```

Tres cosas que importan:

- **El estado de los plugins no vive en `.claude.json`.** Está en `settings.json` y en `plugins/*.json`. Por eso se respaldan los cuatro.
- **`settings.json` puede ser un enlace simbólico compartido por varias cuentas.** Con `cp -a` el respaldo sería otro enlace al mismo archivo, y al restaurar no volvería nada. `cp -aL` guarda el contenido. Para saber si lo es, `ls -l "$C/settings.json"`.
- **La cuenta por defecto guarda `.claude.json` en `$HOME/.claude.json`**, no dentro de `~/.claude/`. Una ruta `$C/.claude.json` no existe allí y el `[ -e ]` se la salta sin avisar. El bloque ya elige `$J` según el caso.

### 2. Migrar

Con Claude Code, agy y Copilot CLI cerrados. En cada cuenta de Claude Code (mismas reglas de `CLAUDE_CONFIG_DIR`):

```sh
claude plugin uninstall episteme-docs@episteme
claude plugin uninstall episteme@episteme
claude plugin marketplace remove episteme
claude plugin marketplace add Bajmein/episteme-marketplace
```

Una sola vez, la herramienta (por SSH, con una clave dada de alta en GitHub que tenga acceso a los repos de los módulos):

```sh
uv tool uninstall episteme-memory
uv tool install 'git+ssh://git@github.com/Bajmein/episteme-cli@v0.43.2'
```

En cada proyecto, primero quita los registros de la 0.42, porque `episteme add` no los retira: quedarían dos servidores y cada hook correría dos veces.

- La clave `episteme` de `.mcp.json`, `.agents/mcp_config.json` y `.github/mcp.json`.
- En `.claude/settings.json` y `.claude/settings.local.json`: los permisos que empiezan por `mcp__episteme__`, el valor `episteme` de `enabledMcpjsonServers` y los hooks con `"server": "episteme"`.
- Las copias `episteme-hook.py` y `episteme-messages.py` de `.agents/hooks/` y `.github/hooks/`.

Si usabas agy, quita también un servidor `episteme` de `~/.gemini/config/mcp_config.json` y un hook `episteme` de `~/.gemini/config/hooks.json`: tapan o duplican lo que escribe `add`.

Después:

```sh
episteme init
episteme config set --local project <nombre>   # el que usaba --project, si no es el de la carpeta
episteme add memory --client claude            # y docs, messages, agy o copilot si los usas
```

Si hay proyectos dentro de otros, migra primero los de dentro: `episteme` usa el `.episteme/config.toml` más cercano hacia arriba. El plugin se instala por cuenta y proyecto, así que en las demás cuentas corre, desde el proyecto, `claude plugin install episteme-memory@episteme --scope local`.

### 3. Volver a la 0.42

1. Cierra Claude Code, agy y Copilot CLI.

2. Cambia la herramienta (una sola vez):

   ```sh
   uv tool uninstall episteme-cli
   uv tool install episteme-memory==0.42.0
   ```

   No sirve instalar encima: `uv` falla con `Executable already exists: episteme`.

3. Restaura el estado de los plugins, por cada cuenta (mismas reglas de `CLAUDE_CONFIG_DIR` que en los respaldos):

   ```sh
   F=<fecha>
   if [ -n "$CLAUDE_CONFIG_DIR" ]; then C=$CLAUDE_CONFIG_DIR; else C=$HOME/.claude; fi
   for f in "$C/settings.json" "$C/plugins/installed_plugins.json" "$C/plugins/known_marketplaces.json"; do
     [ -e "$f.bak-episteme-$F" ] && cp "$f.bak-episteme-$F" "$f"
   done
   ```

   Es `cp` sin `-a` a propósito: escribe a través del enlace simbólico y no lo rompe. Si `settings.json` es compartido, cada cuenta vuelve a escribir el mismo contenido; no pasa nada. Con eso vuelven el marketplace `episteme` de tipo carpeta y los plugins `episteme@episteme` y `episteme-docs@episteme` 0.42. No hace falta tocar la caché de plugins.

   **No restaures `.claude.json`.** La migración solo le cambia contadores de uso de plugins y marcas de proyecto. Restaurarlo borra lo que Claude Code anotó después del respaldo. Es más grave en la cuenta por defecto, cuyo `$HOME/.claude.json` guarda también los MCP de usuario.

4. Restaura cada proyecto, desde su raíz:

   ```sh
   F=<fecha>
   rm -rf .episteme
   for p in .mcp.json .claude/settings.json .claude/settings.local.json .github/mcp.json; do
     if [ -e "$p.bak-episteme-$F" ]; then cp -a "$p.bak-episteme-$F" "$p"; elif [ -e "$p" ]; then echo "sin respaldo: $p"; fi
   done
   for p in .agents .github/hooks .github/instructions; do
     if [ -e "$p.bak-episteme-$F" ]; then rm -rf "$p"; cp -a "$p.bak-episteme-$F" "$p"; elif [ -e "$p" ]; then echo "sin respaldo: $p"; fi
   done
   ```

   `rm -rf .episteme` quita el `config.toml` que creó `episteme init`. Las carpetas se reemplazan enteras para que desaparezcan los archivos que añadió la 0.43 y vuelvan las copias de hooks de la 0.42.

   `sin respaldo: <ruta>` nombra algo que no existía al respaldar. Si lo creó `episteme add`, bórralo o quita de él lo que nombre `episteme`: si se queda, el cliente seguirá buscando los servidores de la 0.43.

5. Comprueba. La suma de cada archivo debe coincidir con la de antes de migrar:

   ```sh
   uv tool list                          # episteme-memory v0.42.0
   episteme --help | head -2             # usage: episteme [-h] [--vault VAULT] [--project PROJECT]
   claude plugin list                    # episteme@episteme y episteme-docs@episteme, 0.42.0, scope user
   claude plugin marketplace list        # episteme, origen carpeta
   sha256sum .mcp.json .claude/settings.local.json .agents/hooks.json .agents/mcp_config.json .github/mcp.json .github/hooks/episteme.json
   ls -l "${CLAUDE_CONFIG_DIR:-$HOME/.claude}/settings.json"   # sigue siendo un enlace, si lo era
   ```

   Abre Claude Code en el proyecto: la bienvenida (`episteme · memoria de <proyecto>`) tiene que llegar. En agy y Copilot, corre su hook a mano (ver más abajo).

El vault no se restaura. La 0.42 lo lee tal cual, también después de que lo usara la 0.43. Quedan en `.index/` los archivos de la 0.43 (`memory.db`, `applied.json`, `trust.json`): no estorban.

### Bienvenida de agy y Copilot con la 0.42

Desde la raíz del proyecto:

```sh
echo '{"conversationId":"prueba-'$(date +%s)'","workspacePaths":["'"$PWD"'"]}' | uv run --no-config --quiet --script .agents/hooks/episteme-hook.py --client agy --event SessionStart
echo '{"sessionId":"prueba-'$(date +%s)'","cwd":"'"$PWD"'"}' | COPILOT_PROJECT_DIR="$PWD" uv run --no-config --quiet --script .github/hooks/episteme-hook.py --client copilot --event sessionStart
```

Cada uno imprime un JSON con `episteme · memoria de <proyecto>`. La bienvenida sale una vez por sesión: con un id repetido, el segundo intento imprime `{}`. Por eso el id lleva la hora.

## Uso

Con los servidores conectados, Claude recibe las instrucciones de uso en el handshake de MCP: carga el contexto de la tarea con `context`, busca antes de decidir con `search` y guarda decisiones, lecciones y errores con `remember`. Los hooks hacen el resto: bienvenida al primer mensaje de cada sesión y otra vez tras compactar, recordatorios vencidos y memorias que vienen al caso según cada mensaje y lo que nombró Claude en su última respuesta (también de los proyectos hermanos de `[recall] groups`), `context(mode="constraints")` antes de editar un archivo, `context(mode="surface")` después de leerlo o editarlo (sin repetir lo que la sesión ya recibió), el estado de la sesión al compactar o con `/clear` y una copia de cada plan al salir de plan mode. Para que Claude guarde algo, basta con decirle «recuerda que…». El detalle de cada tool está en [Tools](tools.md).

En agy y Copilot CLI los hooks dan la bienvenida y el contexto de cada mensaje y, con `messages`, los mensajes entre agentes. No hay `surface`, `constraints`, extractor ni copia de planes, porque no tienen esos eventos (ver [Hooks](hooks.md)).
