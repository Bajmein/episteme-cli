---
titulo: {{titulo_yaml}}
sesion: {{sesion}}
cuenta: {{cuenta}}
proyecto: {{proyecto}}
rama: {{rama}}
inicio: {{inicio}}
fin: {{fin}}
zona: {{zona}}
modelo: {{modelo}}
claude_code: {{version}}
mensajes_de_{{usuario}}: {{mensajes_usuario}}
llamadas_a_herramientas: {{herramientas}}
compactaciones: {{compactaciones}}
---

# Sesión «{{titulo}}»

| | |
|---|---|
| Proyecto | `{{proyecto}}` (rama `{{rama}}`) |
| Cuenta | {{cuenta}} |
| Inicio – fin | {{inicio}} – {{fin}} ({{zona}}) |
| Modelo | {{modelo}} · Claude Code {{version}} |
| Cifras | {{mensajes_usuario}} mensajes de {{usuario}} · {{herramientas}} llamadas a herramientas · {{compactaciones}} compactaciones |
| Transcript | `{{jsonl}}` |

Cada `##` es un turno: {{usuario}}, Claude, otra sesión, una tarea en segundo plano o una
compactación. Los encabezados escritos dentro de un turno bajan hasta `###`. Cada llamada a
una herramienta va con su resultado debajo (`↳`), cortado a {{max}} caracteres.

{{conversacion}}
