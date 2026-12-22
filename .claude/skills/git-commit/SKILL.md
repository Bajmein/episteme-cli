---
name: git-commit
description: Tras un `! git status` de kenno, pregunta si quiere hacer commit y, si dice que sí, separa los cambios en commits atómicos según cuántos archivos y cambios lógicos haya. Úsala siempre que el mensaje de kenno sea la salida de `git status` (un bloque `<bash-input>git status…</bash-input>` con su `<bash-stdout>`), aunque no escriba nada más, y también cuando pida «haz commit», «commitea esto» o /git-commit.
argument-hint: "[un solo commit | solo staged | pista para el mensaje]"
---

# /git-commit: preguntar tras `git status` y commits atómicos

Argumentos: $ARGUMENTS

Cuando kenno ejecuta `! git status` está mostrando qué hay pendiente porque quiere hacer
commit. No respondas con un resumen del status ni con «¿qué quieres hacer?»: **pregunta si
hacer commit**, con una propuesta concreta.

Si kenno ya pidió el commit («haz commit», /git-commit), no preguntes si quiere hacerlo: ve al
paso 3. Pregunta solo si la división en commits no es obvia.

## 1. Leer los cambios

Desde la raíz del repo y en una sola llamada:

```bash
git status --short --branch
git diff --staged --stat; git diff --stat
git diff --staged; git diff
git log -8 --format='%s'
```

Lee también los archivos sin rastrear (`??`) que vayan a entrar, salvo binarios o
generados. Si un diff es enorme, basta con `--stat` y los hunks necesarios para agrupar.

## 2. Proponer y preguntar

Agrupa por **cambio lógico**, no por archivo ni por carpeta:

- **Un archivo o un solo cambio lógico** → un commit. No partas por partir.
- **Varios archivos** → un commit por cada cambio que se entienda solo y que se pueda revertir
  sin romper otro. Van juntos: el código y su test, el código y su doc, el rename y sus usos.
  Van separados: un fix y una feature, un refactor y un cambio de comportamiento, ajustes
  de configuración sin relación entre sí, formato o lint aparte de la lógica.
- **Un archivo con dos cambios sin relación** (p. ej. dos claves distintas de
  `settings.json`) → se puede separar por hunks (ver paso 3). Proponlo solo si el resultado
  es claro; si no, un commit que mencione los dos cambios.
- **Stage**: si kenno ya tiene cosas en stage y otras no, eso es una señal. Propón primero
  commitear solo lo que está en stage y pregunta qué hacer con el resto.
- **No proponer**: `.env`, credenciales, claves, volcados, `node_modules`, builds. Si
  aparecen, avisa y déjalos fuera.

Pregunta con `AskUserQuestion`, en una pregunta que se entienda sola (nombra la rama y los
archivos):

- Opción recomendada: «Sí, N commits» (o «Sí, 1 commit»), con un `preview` que lista cada
  commit: mensaje y archivos (o hunks).
- «Sí, un solo commit», solo si propusiste más de uno.
- «No, todavía no».

Si dice que no, no hagas nada más. Si escribe otra cosa («Other»), ajusta el plan a lo que
pide y no vuelvas a preguntar salvo que quede ambiguo.

## 3. Hacer los commits

Uno por uno, en el orden que tenga sentido (lo que otro necesita va antes):

1. `git add -- <rutas>` con las rutas exactas de ese commit. Nunca `git add -A` ni `git add .`.
2. Para separar hunks de un mismo archivo: `git add -p` es interactivo y no funciona aquí.
   Escribe un parche solo con los hunks de este commit en el scratchpad y aplícalo con
   `git apply --cached <parche>`; comprueba con `git diff --staged` que quedó lo que
   tocaba.
3. Antes de cada commit, `git diff --staged --stat`: que solo esté lo de ese commit.
4. `git commit` con el mensaje en un heredoc (`-m "$(cat <<'EOF' … EOF)"`).

Mensaje:

- Si está la skill `/episteme:convenciones` (plugin episteme), el formato del mensaje sale de
  su `references/commit.md`; el flujo sigue siendo el de esta skill.
- Si no, sigue el estilo de `git log` del repo. Si no hay uno claro: Conventional Commits en español,
  `tipo(ámbito): descripción` en presente («agrega», «corrige»), sin punto final y con menos
  de 72 caracteres.
- Cuerpo solo si el *porqué* no se deduce del título.
- Termina con la línea de atribución `Co-Authored-By` que dé el system-reminder de la sesión
  (el modelo actual), no una copiada de commits anteriores.

Reglas:

- Commit en la rama actual: no crees ramas ni hagas push si kenno no lo pide.
- Nunca `--amend`, `--no-verify` ni `reset` para rehacer. Si un hook (pre-commit, lint)
  falla, el commit no se creó: corrige, vuelve a añadir y haz un commit **nuevo**. Si el hook
  modificó archivos (formateo), añádelos al mismo commit.
- Si algo inesperado aparece a mitad (conflicto, archivo que cambió), para y avisa.

## 4. Informar

Al final, `git log --oneline -<N>` y `git status --short`. Responde con la lista de commits
(hash corto y título) y lo que quedó sin commitear, si queda algo. Di que no hiciste push.
