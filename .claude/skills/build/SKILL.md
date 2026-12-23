---
name: build
description: "Ejecuta un módulo o una fase de ROADMAP.md: lo orquesta con /episteme-agentic:agentic-boost (un módulo) o /episteme-agentic:agentic-swarm (una tanda disjunta), verifica su criterio de terminado, revisa y mezcla su PR o sus PR y lo marca como listo en el plan. Con --adv-agy añade una revisión adversarial con agy (Gemini Neon high)."
argument-hint: "<id de módulo o de fase de ROADMAP.md> [--adv-agy]"
disable-model-invocation: true
---
# /build

Objetivo: `$ARGUMENTS`, un id de módulo o de fase de `ROADMAP.md` (raíz del repo, excluido de git). El plan es la fuente de verdad: sus decisiones cerradas no se discuten aquí.

`--adv-agy` es opcional y no forma parte del id: activa la revisión con agy del paso 5. Sin él, no se llama a agy.

## 1. Resolver el objetivo

1. Lee `ROADMAP.md` entero: el prompt del orquestador, las decisiones, las reglas y el apartado del id.
2. Sin argumento, o si el id no existe: lista los módulos que no están listos y cuyas dependencias sí lo están, y pregunta cuál. No adivines.
3. **Ola** (el plan llama así a las fases; acepta `0`…`5`, `Ola 2` o `fase 2`): son sus módulos que no están listos, en orden de dependencias. Los que el plan marca como paralelos y no comparten archivos ni repos van en la misma tanda.
4. **Módulo ya listo:** dilo y detente, salvo que kenno pida rehacerlo.

## 2. Precondiciones (todas antes de lanzar nada)

- Cada dependencia del módulo está marcada como lista en el plan. Si falta una, nómbrala y detente.
- Las precondiciones del módulo se cumplen hoy: compruébalas con comandos, no con lo que dice el plan. Si no se cumplen, el primer paso es cumplirlas o detenerse y decírselo a kenno.
- Una pregunta abierta (P1…P10) que el módulo necesita y que no está cerrada: detente y pídela a kenno.
- `context(mode="task", task="<id>: <objetivo del módulo>")` de episteme.
- El uso de la cuenta está por debajo del 90 %: `/episteme-agentic:agentic-boost` y `/episteme-agentic:agentic-swarm` gastan mucho.

## 3. Orquestar con /episteme-agentic:agentic-boost o /episteme-agentic:agentic-swarm

**Qué usar.** Lo decide el plan, no la dificultad que parezca tener la tarea. Mira «Paralelizable» y «Repos y archivos que toca» de cada módulo:

| Objetivo | Skill | Forma |
|---|---|---|
| Un módulo | `episteme-agentic:agentic-boost` | Primera pasada, después **al menos una ronda adversarial** (un Sonnet nuevo que lee el módulo por su cuenta, intenta romper lo hecho, por ejemplo invirtiendo el orden de los tests o con entradas límite, y corrige). Nunca saltes esa ronda. Con `--adv-agy`, agy llega después, en el paso 5. |
| Tanda de 2 o más módulos que no comparten archivos ni repos | `episteme-agentic:agentic-swarm` | Un trabajador por módulo y **un verificador común** que lee todos los diffs: corrección de cada uno y que sean coherentes entre sí (la misma estructura, la misma dependencia y los mismos entry points en repos hermanos). |
| Tanda cuyos módulos comparten archivos | `episteme-agentic:agentic-boost` | Uno a uno, en el orden de dependencias. |

- Sin anidar: un trabajador de `/episteme-agentic:agentic-swarm` no lanza su propio `/episteme-agentic:agentic-boost`.
- `/episteme-agentic:agentic-teamwork` no se usa desde `/build`: sirve para un proyecto que todavía no tiene plan, y aquí el plan ya está aprobado.

**Encargo autosuficiente**, el mismo para las dos skills (los subagentes no ven el plan ni esta conversación):

- el id y el texto del módulo, copiado del plan (objetivo, archivos o repos, pasos, criterio de terminado);
- las decisiones y las reglas del plan que lo tocan, **más las reglas de los módulos posteriores que construyen sobre él**. Ejemplo: `M2.3a` tenía que saber que las reglas comunes de la Ola 3 ponen `API_VERSION` en `episteme_<c>/__init__.py`;
- en qué carpeta se trabaja (`~/BenjaLabs/agentic/<repo>`) y sus comandos de verificación (de su `CLAUDE.md`, o los del plan si el repo es nuevo).

**Requiere el sí explícito de kenno en esta sesión, antes de cada paso:** crear, renombrar o borrar repos; mover tags; publicar en PyPI; registrar o cambiar MCP o plugins en las cuentas de Claude Code (con respaldo de cada `.claude.json`); tocar agy, Copilot, mise, los `CLAUDE.md` o las memorias que reemplaza el plan. Si un subagente llega a uno de esos pasos, se detiene y pregunta.

Git: rama propia por módulo (`feat/<id>-…` o `chore/<id>-…`), commits en inglés con Conventional Commits, y a `main` solo por PR. Cada subagente abre el PR de su módulo (`gh pr create`) y no lo mezcla: lo mezcla el coordinador en el paso 6. Una ronda nueva sobre un PR abierto no puede cambiarse a esa rama si otro worktree ya la tiene: parte de `origin/<rama>` en una rama local y empuja con `git push origin HEAD:<rama>`, sin `--force`.

## 4. Verificar

- Corre tú el criterio de terminado del módulo, con sus comandos, y lee la salida. Con el resumen del subagente no basta.
- En este repo, los comandos de `CLAUDE.md` según lo que se tocó (`ruff`, `ty`, `pytest -n auto`, `bandit`…).
- Con `/episteme-agentic:agentic-swarm`, el verificador no te reemplaza: corres tú el criterio de cada módulo.
- Si algo falla, otra ronda con el fallo concreto: un `/episteme-agentic:agentic-boost` nuevo, o con `/episteme-agentic:agentic-swarm`, se reanuda al trabajador que lo causó. Tras dos rondas sin verde, detente y dale a kenno el fallo y lo que se intentó.

## 5. Revisión adversarial con agy (solo con `--adv-agy`)

Sin `--adv-agy`, salta este paso entero. Con él y con el criterio en verde, agy (Gemini Neon high) revisa el módulo en solo lectura. Lánzalo desde la carpeta del repo del módulo y en segundo plano:

```bash
agy --model gemini-4-neon-high --output-format json --mode plan --print-timeout 30m \
  --settings '{"permissions":{"allow":["mcp(episteme-memory/*)"]}}' -p '<prompt>'
```

El prompt lleva el texto del módulo, la rama o el diff (`git diff main...HEAD`) y el criterio de terminado. Pídele que compruebe:

- que cumple cada punto del módulo y las decisiones del plan;
- que no toca nada fuera de su alcance;
- qué riesgos quedan.

Que separe lo **bloqueante** de las **sugerencias**. Al leer la salida, exige `status: "SUCCESS"` en el JSON y mira `denied_actions` y `stderr`: un permiso negado no da error, pero deja la revisión incompleta.

- **Bloqueante:** se corrige con otra ronda (como en el paso 4), solo con los bloqueantes, y se vuelve a verificar (paso 4) y a revisar (paso 5).
- **Sugerencias:** se le pasan a kenno, sin aplicarlas solo.
- **agy no está o falla:** dilo y no mezcles; la revisión que kenno pidió no se da por hecha.

## 6. Revisar y mezclar el PR

Sin pedir permiso, con el criterio en verde (y, con `--adv-agy`, sin bloqueantes de agy), revisas y mezclas tú cada PR del objetivo.

1. **CI completo en verde** sobre el último commit del PR: `gh pr checks <n> --watch --fail-fast`. Valen todos los checks, incluidos Windows, CodeScene, CodeQL y `dependency-review`. Si falla CodeScene, mira su comentario en el PR: en este repo exige 10.00 en los archivos nuevos, también en los tests.
2. **Revisión del PR:**
   - Lee los comentarios y las revisiones (`gh pr view <n> --comments` y `gh api repos/<owner>/<repo>/pulls/<n>/comments`) de CodeScene, Copilot, CodeQL y cualquier otro.
   - Lo que sea un defecto real del módulo se corrige con otra ronda (paso 4), que pasa otra vez por los pasos 4, 5 y 6.1.
   - Lo que no sea un defecto real se le pasa a kenno como sugerencia, sin responder en el PR.
3. **Mezcla:**
   - `gh pr merge <n> --squash --delete-branch --match-head-commit <SHA completo>`, el de 40 caracteres: GitHub rechaza uno abreviado.
   - Con varios PR, mézclalos en orden de dependencias.
   - Antes de cada PR, mira `gh pr view <n> --json mergeStateStatus`:
     - `BEHIND`: `gh pr update-branch <n>` y vuelve a esperar el CI (6.1).
     - Conflicto: una ronda que lo resuelva rebasando sobre `origin/main`, sin `--force`: rama local desde `origin/<rama>`, `git merge origin/main` y push.
   - Si un PR está apilado sobre otro, cámbiale antes la base a `main` (`gh pr edit <n> --base main`). Si no, al borrar la rama de abajo GitHub cierra el de arriba.
4. **Después de mezclar:**
   - Espera el CI de `main` (`gh run list --branch main`). Si falla, detente y dale a kenno el fallo: no reviertas por tu cuenta.
   - Haz `git pull --ff-only` en el checkout principal.
   - Borra los worktrees que creaste (`git worktree remove`).

Mezclar no exige el sí de kenno, pero lo de la lista del paso 3 sí: crear tags, publicar o tocar los repos sigue esperando su aprobación.

## 7. Marcar como listo

Solo con el criterio en verde (y, con `--adv-agy`, sin bloqueantes de agy) y con el PR mezclado y el CI de `main` en verde. En `ROADMAP.md` (sección 8), los módulos son `#### \`M<ola>.<n>\` · <título>` seguidos de viñetas. Agrega como primera viñeta del módulo, justo bajo su título:

```
- **Estado:** ✅ listo (AAAA-MM-DD · <rama>, PR #<n>, mezclado en <commit de main> · <comando del criterio>: <resultado>)
```

Con `--adv-agy`, termina con ` · revisión agy: sin bloqueantes` antes del paréntesis final.

Es la convención de «Reglas operativas» (sección 7.2): sin esa línea, un módulo está pendiente. Cambia solo eso: el resto del plan no se toca. Una ola se marca con `✅` en su fila de la tabla de 7.2 cuando todos sus módulos están listos. Si el objetivo fue `M0.5` u otro que cierra preguntas, anota también la respuesta en la columna «Estado» de la tabla de la sección 6.

Luego:

- `session(action="save")` en episteme.
- Si se cerró una decisión o salió una lección, guárdala con `remember`. Si el módulo reemplaza memorias, usa `revise`, pero solo las que el plan lista y con el sí de kenno.

## 8. Informe

En pocas líneas:

- qué se hizo, con la evidencia y los PR mezclados (número y commit de `main`);
- con `--adv-agy`, el veredicto de agy, con las sugerencias pendientes;
- qué quedó esperando el sí de kenno;
- qué módulos quedan desbloqueados ahora.
