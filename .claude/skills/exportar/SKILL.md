---
name: exportar
description: Exporta la sesión actual de Claude Code (u otra, por id o ruta al .jsonl) a un Markdown limpio con plantilla, listo para /grow o para archivar. Trae los turnos, cada herramienta con su resultado, los mensajes escritos a mitad de turno, los de otras sesiones, las tareas en segundo plano y las compactaciones, y oculta secretos. Úsala cuando kenno pida exportar la sesión, guardar el transcript o prepararlo para /grow; en lugar del /export de Claude Code.
argument-hint: "[destino.md | carpeta/] [--sesion <id|ruta>] [--sin-herramientas] [--ocultar-env <archivo>]"
---

# /exportar: la sesión a Markdown

Argumentos: $ARGUMENTS

## 1. Exportar

Desde el directorio del proyecto, con el directorio base de esta skill (está en la primera
línea, «Base directory for this skill»):

```bash
node "<directorio base>/exportar.mjs" $ARGUMENTS
```

- Sin argumentos exporta **esta** sesión (`$CLAUDE_CODE_SESSION_ID`) a
  `.sessions/AAAA-MM-DD-<título>.md` del directorio actual. Cada repo tiene su `.sessions/`:
  corre el export desde la raíz del repo de la sesión. El título es el nombre de la sesión
  (`/rename`).
- Un `.md` o una carpeta cambian el destino. `--sesion <id|prefijo|ruta>` exporta otra sesión;
  la busca primero en la cuenta actual y después en las demás.
- Si el destino existe y es de la misma sesión, lo actualiza. Si es de **otra** sesión, falla;
  no uses `--forzar` sin que kenno lo diga.
- La plantilla del encabezado es `plantilla.md`, al lado del script: frontmatter y tabla con
  marcadores `{{…}}`. Un marcador desconocido hace fallar el export. `--plantilla` usa otra.

## 2. Secretos

El script siempre oculta los valores de los `.env` y `.env.*` del directorio de la sesión y lo que
parezca una credencial (`secretos.mjs`): `Basic`/`Bearer`, claves privadas, tokens con prefijo
conocido, contraseñas en una URL y asignaciones a nombres como `password`, `token` o `api_key`. Un
secreto suelto en una frase no se reconoce. Si la sesión trabajó con
credenciales de **otros** directorios (por ejemplo, el `.env` de otro proyecto),
pásalos con `--ocultar-env` (uno por archivo). Las cifras que imprime son para ti; no van en la
respuesta (ver 3).

## 3. Comprobar y responder

- Si avisa que el archivo **no está ignorado por git**, díselo a kenno y pregúntale si agrega
  la carpeta al `.gitignore`. No la agregues por tu cuenta.
- **Tu respuesta a kenno tras exportar es una sola línea: la ruta relativa entre backticks**
  (la primera línea que imprime el script, tal cual),
  por ejemplo `` `.sessions/2026-10-24-titulo.md` ``. Nada más: sin cifras, sin explicación, sin
  frase de introducción ni de cierre. kenno la copia tal cual para adjuntarla.
- Única excepción: si el export avisó que el archivo no está ignorado por git, haz esa pregunta
  en una línea aparte antes de la ruta, y deja la ruta como última línea.
- Si avisa que hay archivos **ya versionados** en la carpeta, pregunta si los sacas con
  `git rm --cached` y **espera la respuesta**: nunca preguntes y lo hagas en el mismo turno.
- Si esas preguntas abren un intercambio (crear el `.gitignore`, `git rm --cached`), ciérralo
  con la ruta del export como **última línea**, igual que arriba: kenno la necesita para
  copiarla. *(Añadido 2026-11-02: tras un desvío así, kenno tuvo que preguntar «y exportaste la
  sesión?», y el `git rm --cached` se corrió en el mismo turno en que se preguntó.)*
- El export incluye la invocación de `/exportar`, pero no lo que pase después. Para un /grow
  de la sesión entera, exporta al final.
