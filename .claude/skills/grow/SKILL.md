---
name: grow
description: Auto-mejora a partir de una sesión exportada con /exportar. Lee el transcript entero, extrae correcciones, frustraciones, instrucciones repetidas, contexto tardío, bloqueos, fallos hallados tarde y rodeos, y propone (con evidencia) reglas, skills, agentes, scripts, hooks o documentos que lo evitarían. kenno la invoca con la ruta del transcript.
argument-hint: <transcript>
disable-model-invocation: true
---

# /grow: aprender de una sesión exportada

Transcript: $ARGUMENTS

Si `$ARGUMENTS` está vacío o la ruta no existe, **para y dilo**: no busques otro archivo ni adivines.

El objetivo es que la próxima sesión del mismo tipo salga mejor, no resumir esta. Solo cuenta lo que hay en el transcript: no inventes sentimientos, hechos ni causas que no estén escritos. Esta skill **no toca sitios ni producción**. En modo plan, todo lo de abajo se vuelca al plan y no se implementa hasta salir de él.

## 1. Leer el transcript completo, por tramos

Lo esperado es un export de `/exportar` (frontmatter con `sesion:`; cada herramienta con su resultado; los mensajes escritos a mitad de turno marcados). Si te pasan un `.jsonl`, un export del `/export` nativo o uno sin frontmatter, regenéralo antes con `/exportar --sesion <id>`: los otros formatos pierden los mensajes que kenno escribe mientras Claude trabaja.

Léelo entero con `Read` (`offset`/`limit`; los tramos largos no caben de una vez). No resumas ni propongas nada antes de haber leído hasta la última línea. Si es enorme, puedes repartir tramos entre subagentes, pero cada hallazgo vuelve con su número de línea y tú verificas los que vayas a proponer.

## 2. Extraer, con número de línea

Una lista de hallazgos, cada uno con `línea N` y una cita corta:

- **Correcciones de kenno** («no, así no», una orden que rectifica lo hecho).
- **Frustraciones dichas** («me molesta», «de nuevo»), con sus palabras exactas.
- **Instrucciones repetidas o reexplicadas** (lo que se dijo dos o más veces, o a varias sesiones).
- **Contexto que llegó tarde** (un dato que cambió el trabajo cuando ya estaba avanzado).
- **Rechazos y bloqueos** (permisos, clasificador del modo auto, una sesión que se negó a algo).
- **Fallos encontrados tarde** (los que aparecieron en una revisión y no en la verificación propia).
- **Rodeos manuales** (algo que se hizo a mano o con un script suelto y debería ser una herramienta).
- **Lo que funcionó y conviene fijar** (un patrón que ahorró idas y vueltas).

## 3. Situar cada hallazgo en su destino

Destinos posibles: regla de un `CLAUDE.md` o de un `SKILL.md`, skill nueva, agente, script, hook o ajuste (con la skill `update-config`; en esta máquina los ajustes de usuario se editan en `~/.config/claude-shared/settings.json`, ver `claude-multicuenta`), documento o estándar, o una fase del repo.

**Grow hace crecer a su propio repo**: el de la sesión, el que tiene en `.sessions/` el export (o el `proyecto:` de su frontmatter). Ese es el destino por defecto de cada propuesta. Al común (`~/.config/claude-shared`) solo va lo que vale igual en todos los repos: un hecho de la máquina (el shell, las cuentas) o una mejora de `/grow` o `/exportar`. La propuesta dice por qué no va al repo.

**Permisos**: un cambio de permisos (`allow`, `ask` o `deny`, del repo o del común) va como propuesta propia, con lo que pasa a permitir o deja de prohibir. Se aplica solo si kenno dice que sí; nunca va escondido dentro de otro cambio.

**Antes de proponer, mira qué existe ya** en el repo de la sesión (`CLAUDE.md`, `skills/`, `agents/`, `docs/`, fases) y en `~/.config/claude-shared` (`CLAUDE.md`, `skills/`, `agents/`), para no duplicar ni contradecir. Respeta las reglas del repo: las que dicen cuándo se ejecuta cada fase, si no se admiten dependencias, dónde van las notas, qué no se importa en un `CLAUDE.md`. Un cambio al común afecta a **todas las cuentas que lo comparten**: dilo.

## 4. Proponer solo lo que valga la pena

Descarta lo que ocurrió una vez y no volverá. De cada propuesta: qué es, dónde va, la evidencia (las líneas) y qué evita. Las decisiones van en **un solo `AskUserQuestion`**: cuáles se aplican (multiselección) y, donde las haya, las alternativas reales, con la recomendada primero. No preguntes lo que tiene una respuesta convencional.

## 5. Implementar lo aprobado

Cada pieza con su verificación (`node --check`, `zsh -n`, ejecutar el script, `jq empty` tras tocar un JSON, que la skill aparezca en la lista). Edita en la fuente real (el repo o `~/.config/claude-shared`), nunca en las copias por cuenta. Si creas una skill o un agente en `~/.config/claude-shared/`, corre `claude-shared-setup --link-extras` y comprueba el enlace en las cuentas. Al final, un resumen corto: qué se cambió, dónde, y lo que queda pendiente de kenno (lo que no pudiste probar, dilo).

## 6. El export vive en `.sessions/` de su repo

Cada repo tiene su carpeta `.sessions/` y ahí quedan sus exports (`/exportar` escribe ahí por defecto); `/grow` trabaja desde ese export. Si el transcript está en otro lado, propón **copiarlo** al `.sessions/` de su repo y hazlo solo si kenno confirma; el original lo borra kenno si quiere. Si `.sessions/` no está en el `.gitignore` del repo, pregúntale si lo agregas.
