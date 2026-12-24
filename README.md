<div align="center">

![episteme: Agentic Memory & Knowledge Vault. Persistent Knowledge Engine for AI Workflows.](https://raw.githubusercontent.com/Bajmein/episteme-cli/main/static/banner-episteme.jpg)

<a href="https://github.com/Bajmein/episteme-cli/tags"><img alt="Versión" src="https://img.shields.io/badge/versi%C3%B3n-v0.43.11-8B5CF6?style=for-the-badge"></a>
<a href="https://www.python.org/"><img alt="Python" src="https://img.shields.io/badge/python-3.14+-3670A0?style=for-the-badge&logo=python&logoColor=ffdd54"></a>
<a href="https://github.com/Bajmein/episteme-cli/blob/main/LICENSE"><img alt="Licencia MIT" src="https://img.shields.io/badge/licencia-MIT-yellow?style=for-the-badge"></a>
<a href="https://github.com/Bajmein/episteme-cli/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/Bajmein/episteme-cli/ci.yml?branch=main&style=for-the-badge&logo=githubactions&logoColor=white&label=CI"></a>
<a href="https://codecov.io/gh/Bajmein/episteme"><img alt="Cobertura" src="https://img.shields.io/codecov/c/github/Bajmein/episteme/main?style=for-the-badge&logo=codecov&logoColor=white&label=cobertura"></a>

# episteme

**Una sola memoria de proyecto, curada, para todos tus agentes.**

<b>Español</b> · <a href="https://github.com/Bajmein/episteme-cli/blob/main/README.en.md">English</a>

</div>

---

## Qué es

Un agente de IA es como un colega brillante que cada mañana llega sin recordar nada de ayer. **episteme le da una memoria que dura**: una carpeta de notas en Markdown (el *vault*) con las decisiones, las lecciones y la documentación de tus proyectos. Claude Code, agy (Google Antigravity, con Gemini) y GitHub Copilot CLI comparten las mismas memorias.

| | Qué hace por ti |
| :-- | :-- |
| **Recuerda** | Decisiones, lecciones, errores y preferencias, por proyecto |
| **Encuentra** | Busca en todo el vault, sin importar mayúsculas ni tildes |
| **Avisa a tiempo** | Muestra las normas de un archivo antes de editarlo |
| **Retoma** | Recupera en qué ibas tras compactar o `/clear` |
| **Guarda tus planes** | Copia cada plan que apruebas |
| **Cuida el orden** | Detecta duplicados y vencidas; rechaza contraseñas |

**Tus notas son archivos Markdown tuyos y no salen de tu máquina** (se abren con [Obsidian](https://obsidian.md/) o cualquier editor). Solo usa la red al instalar, para ver si hay una versión nueva y con `/episteme-docs:docs`, si la usas.

> [!NOTE]
> **Versión actual: v0.43.11.** Funciona en Linux, macOS y Windows. Las novedades, en el [CHANGELOG](https://github.com/Bajmein/episteme-cli/blob/main/.github/CHANGELOG.md).

### Cómo funciona

<p align="center">
  <img src="https://raw.githubusercontent.com/Bajmein/episteme-cli/main/static/diagrams/arquitectura.png" alt="Claude Code (el agente y sus hooks) y, si los activas, agy y Copilot CLI llaman a los servidores de episteme, que leen y escriben las notas Markdown del vault (memorias, documentación, sesiones y planes) y mantienen un índice de búsqueda; Obsidian puede abrir el mismo vault" width="880">
</p>

episteme es un programa pequeño que corre en tu máquina y es la única puerta al vault: valida lo que se guarda y lo indexa para buscar rápido. Los agentes lo usan con sus herramientas; en Claude Code, además, los *hooks* lo llaman solos en momentos fijos, y en agy y Copilot CLI al empezar y en cada mensaje.

| | Claude Code | agy | Copilot CLI | Otro cliente MCP |
| :-- | :-: | :-: | :-: | :-: |
| Herramientas (buscar, leer, guardar) | Sí | Sí | Sí | Sí |
| Automatismos (hooks) | Sí | Parcial: bienvenida y contexto por mensaje | Parcial: bienvenida y contexto por mensaje | No |

<details>
<summary><b>Glosario rápido</b></summary>

| Término | Qué significa |
| :-- | :-- |
| **Vault** | La carpeta con todas las notas: memorias, documentación, sesiones y planes |
| **Memoria** | Una nota corta con algo que vale la pena recordar |
| **Herramienta (tool)** | Una acción que Claude le pide a episteme: buscar, leer, guardar |
| **Hook** | Un automatismo del agente (Claude Code, agy o Copilot CLI) que llama a una herramienta sin que nadie lo pida |
| **MCP** | El protocolo con el que los agentes se conectan a programas como episteme |

</details>

## Instalación

Primero instalas la CLI `episteme`, una vez por máquina. Después, en cada proyecto, eliges qué componentes quieres.

| Componente | Qué añade |
| :-- | :-- |
| `memory` | Memorias, estado de las sesiones y planes |
| `docs` | Documentación de terceros dentro del vault |
| `messages` | Mensajes entre agentes |
| `agentic` | Skills y agentes para trabajar con varios agentes y para dar forma al proyecto |
| `python` | Skills para escribir Python |
| `rust` | Skills para escribir Rust |
| `git` | Skills para commits, PR y publicación |
| `channel` | Una skill para encender o apagar los avisos por Discord de `episteme-channel`, que se instala aparte |

**Necesitas** [uv](https://docs.astral.sh/uv/) (consigue Python si falta) y Git.

> [!IMPORTANT]
> Los repos de los componentes todavía son privados: necesitas acceso. `episteme add` los baja por SSH, con una clave dada de alta en GitHub; un helper de credenciales para HTTPS no basta. También puedes instalar la CLI por SSH, con `git+ssh://git@github.com/Bajmein/episteme-cli@v0.43.11`.

```bash
uv tool install 'git+https://github.com/Bajmein/episteme-cli@v0.43.11'
```

En la raíz de tu proyecto:

```bash
episteme init          # crea el vault y enlaza el proyecto
episteme add memory    # y docs, messages, agentic, python, rust, git o channel, si los quieres
```

`add` registra el servidor, los hooks y los permisos en Claude Code, agy y Copilot CLI, e instala el plugin. Luego reinicia tu agente. En Windows no instala el componente: te muestra el comando que tienes que correr.

| Para | Comando |
| :-- | :-- |
| Ver cómo está el proyecto | `episteme status` |
| Quitar un componente | `episteme remove <componente>` |
| Poner todo al día | `episteme update` |

Las opciones y los casos especiales están en la [guía de instalación](https://github.com/Bajmein/episteme-cli/blob/main/docs/instalacion.md#añadir-y-quitar-componentes). Si vienes de la 0.42, sigue [estos pasos](https://github.com/Bajmein/episteme-cli/blob/main/docs/instalacion.md#pasar-de-la-042-a-la-043-y-volver).

## Uso diario

No hay comandos que aprender: se usa conversando con Claude.

<p align="center">
  <img src="https://raw.githubusercontent.com/Bajmein/episteme-cli/main/static/diagrams/ciclo-memoria.png" alt="Ciclo de una memoria en episteme, alrededor del vault: guardar con remember, encontrar con search y read, avisar a tiempo con context, corregir con revise y ordenar con /episteme-memory:mantencion" width="720">
</p>

| Tú | episteme |
| :-- | :-- |
| Empiezas una sesión | Entrega las normas, los recordatorios y las memorias clave |
| Escribes un mensaje | Sugiere las memorias que vienen al caso, también de los proyectos hermanos que declares y de lo que nombró Claude en su última respuesta |
| Dices «recuerda que…» | Guarda una memoria, salvo que ya exista una casi igual |
| Preguntas «¿qué decidimos sobre…?» | Claude busca en el vault antes de responder |
| Claude va a editar un archivo | Le muestra las normas de ese archivo |
| Apruebas un plan | Guarda una copia y dice dónde quedó tras limpiar el contexto |
| Compactas o usas `/clear` | Recupera el estado del trabajo |

Para algunas tareas hay atajos:

| Atajo | Para qué |
| :-- | :-- |
| `/episteme-memory:sesion` | Guardar en qué estás (`guardar`) y retomarlo (`retomar`) |
| `/episteme-memory:mantencion` | Revisar contigo duplicados, contradicciones y vencidas |
| `/episteme-memory:reminder <texto>` | Dejar un recordatorio para una fecha o, sin fecha, para la próxima sesión |
| `/episteme-docs:docs [suite]` | Poner al día la documentación de terceros |
| `/episteme-messages:messages` | Escribir a otra sesión y leer lo que llegó |
| `/episteme-agentic:agentic-scaffold` | Crear o revisar `README.md`, `CLAUDE.md`, `CHANGELOG.md`, `.github/`, las reglas y `.gitignore` |
| `/episteme-agentic:git-convenciones` | Escribir commits, PR e issues con un formato común |

Cada atajo llega con su componente. En agy y Copilot CLI hay bienvenida y contexto por mensaje, sin el resto de automatismos.

Al abrir una sesión en agy o en Copilot CLI, episteme avisa si falta un componente o si hay una versión nueva (en Claude Code, por ahora, no sale ese aviso); `episteme update` la instala y vuelve a sincronizar tus proyectos.

Si activas `[messages]` en `episteme.toml`, los agentes de Claude Code pueden recibir mensajes de otros agentes aunque estén ociosos: un hook de espera los despierta cuando llega uno ([Mensajes entre agentes](https://github.com/Bajmein/episteme-cli/blob/main/docs/hooks.md#mensajes-entre-agentes-messages)). agy los recibe al empezar cada llamada al modelo y al terminar el turno; esperarlos estando ocioso es opcional (`agy_wait_seconds`, ver [Mensajes en agy](https://github.com/Bajmein/episteme-cli/blob/main/docs/hooks.md#mensajes-en-agy)). Copilot CLI los recibe con cada mensaje tuyo y tras cada herramienta, pero no estando ocioso ([Mensajes en Copilot CLI](https://github.com/Bajmein/episteme-cli/blob/main/docs/hooks.md#mensajes-en-copilot-cli)). Desactivado, no hace nada.

Por dentro, cada componente trae sus herramientas: `memory`, las de buscar, leer, guardar, corregir, revisar, contexto, planes y sesión; `docs`, las de la documentación; y `messages`, la de los mensajes entre agentes. Cada memoria tiene un tipo (decisión, norma, lección…) y una prioridad del 1 al 5; las de 5 son las normas que Claude ve al empezar. Detalle en [Tools y memorias](https://github.com/Bajmein/episteme-cli/blob/main/docs/tools.md#memorias).

<details>
<summary><b>Qué hacen los hooks en cada sesión</b></summary>

<p align="center">
  <img src="https://raw.githubusercontent.com/Bajmein/episteme-cli/main/static/diagrams/hooks-sesion.png" alt="Secuencia del día a día: con cada mensaje, antes y después de usar un archivo y al aprobar un plan, un hook de Claude Code llama a una herramienta de episteme, que responde con la bienvenida, memorias o normas, o guarda una copia del plan en el vault" width="880">
</p>

Los hooks nunca bloquean a Claude ni deciden por él: solo le acercan contexto. Con `[messages]` activo hay dos excepciones, que hacen seguir al agente y nunca lo frenan: el `Stop` de agy devuelve `decision: "continue"` para que lea un mensaje nuevo o un urgente sin atender, y el `agentStop` de Copilot CLI devuelve `decision: "block"` para que atienda un urgente antes de parar. Configuración en [Hooks](https://github.com/Bajmein/episteme-cli/blob/main/docs/hooks.md).

<p align="center">
  <img src="https://raw.githubusercontent.com/Bajmein/episteme-cli/main/static/diagrams/compactar-clear.png" alt="Secuencia de cómo el estado del trabajo sobrevive a /compact y a /clear: al compactar, el resumen escribe el estado al día y episteme lo guarda; lo devuelve con la bienvenida al volver a empezar y, tras /clear, el agente extractor lo pone al día en segundo plano" width="880">
</p>

Al compactar, episteme guarda el estado del trabajo; en una sesión nueva lo retomas con `/episteme-memory:sesion retomar`. Detalle en [Estado de la sesión](https://github.com/Bajmein/episteme-cli/blob/main/docs/sesion.md).

</details>

## Límites

- **Busca por palabras, no por significado.** «marketing» no encuentra «mkt»: por eso cada memoria lleva `keywords` con sinónimos. Con bge-m3 y 147 consultas reales, solo 3 encontraron algo nuevo ([medición](https://github.com/Bajmein/episteme-cli/blob/main/docs/desarrollo.md#medir-si-los-embeddings-aportan)).
- **Avisa, no obliga.** Las normas llegan a tiempo, pero Claude puede ignorarlas.
- **No se ordena solo.** Unificar y resolver contradicciones lo apruebas tú, con `/episteme-memory:mantencion` ([Mantención](https://github.com/Bajmein/episteme-cli/blob/main/docs/mantencion.md)).
- **El filtro de contraseñas no es perfecto.** Conoce los formatos habituales: no dictes secretos. Lo que se trata como dato y lo que se acepta como límite está en [Seguridad](https://github.com/Bajmein/episteme-cli/blob/main/docs/seguridad.md).

## Documentación

| Documento | Contenido |
| :-- | :-- |
| [Instalación](https://github.com/Bajmein/episteme-cli/blob/main/docs/instalacion.md) | La CLI, los componentes, agy y Copilot CLI |
| [Configuración](https://github.com/Bajmein/episteme-cli/blob/main/docs/configuracion.md) | Argumentos, variables, `episteme.toml`, y los comandos `episteme init` (vault y proyecto), `status` y `config` |
| [Tools y memorias](https://github.com/Bajmein/episteme-cli/blob/main/docs/tools.md) | Las herramientas, las memorias y los errores |
| [Estado de la sesión](https://github.com/Bajmein/episteme-cli/blob/main/docs/sesion.md) | Retomar el trabajo tras compactar o `/clear` |
| [Planes](https://github.com/Bajmein/episteme-cli/blob/main/docs/planes.md) | La copia de cada plan |
| [Suites de documentación](https://github.com/Bajmein/episteme-cli/blob/main/docs/documentacion.md) | Documentación de terceros en el vault |
| [Hooks](https://github.com/Bajmein/episteme-cli/blob/main/docs/hooks.md) | Configuración y permisos |
| [Seguridad](https://github.com/Bajmein/episteme-cli/blob/main/docs/seguridad.md) | Qué es dato y qué es orden, defensas y límites aceptados |
| [Mantención](https://github.com/Bajmein/episteme-cli/blob/main/docs/mantencion.md) | Archivado, backup y revisión |
| [Migración de OMEGA](https://github.com/Bajmein/episteme-cli/blob/main/docs/migracion-omega.md) | Traer las memorias de OMEGA |
| [Desarrollo](https://github.com/Bajmein/episteme-cli/blob/main/docs/desarrollo.md) | Tests, lint, CI y release |
| [CHANGELOG](https://github.com/Bajmein/episteme-cli/blob/main/.github/CHANGELOG.md) | Cambios de cada versión |

## Licencia

[MIT](https://github.com/Bajmein/episteme-cli/blob/main/LICENSE), © 2026 Kenno ([benjamincriado.dev](https://benjamincriado.dev/episteme/)).
