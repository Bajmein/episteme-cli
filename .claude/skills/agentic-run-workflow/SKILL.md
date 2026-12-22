---
name: agentic-run-workflow
description: "Escribe y ejecuta un workflow dinámico (portada del /run-workflow de agy): un script que orquesta muchos agentes con agent, parallel, pipeline y phase, para tareas que se parten en piezas independientes o por etapas. En Claude Code usa la tool Workflow."
argument-hint: "<tarea | scripts/archivo.js a re-ejecutar>"
disable-model-invocation: true
---
# /agentic-run-workflow

Tarea: `$ARGUMENTS`. Escribirla aquí es la autorización explícita que exige la tool `Workflow`.

1. Carga la skill `workflow-authoring` antes de escribir el script.
2. Úsalo cuando la misma revisión vaya sobre muchos elementos (un revisor por archivo cambiado), haya etapas (probar y luego arreglar) o bucles revisor-arreglador con resultados estructurados. Para una sola tarea delegada, usa un subagente; si los agentes deben coordinarse entre sí durante el trabajo, `/agentic-swarm`.
3. Llama a `Workflow` con el script (`meta` literal, `phase`, `agent`, `parallel`, `pipeline`). Los agentes no ven el script ni se ven entre sí: pásale a cada uno todo lo que necesita en su prompt, y un `schema` para su resultado. Subagentes en Sonnet 5.5 y esfuerzo medio.
4. Corre en segundo plano: sigue con kenno y resume los resultados cuando llegue la notificación.
5. **Guardar y repetir:** si kenno lo pide, guarda el script en un `.js` del workspace y relánzalo con `scriptPath`.

Tamaño: por defecto, menos de 10 agentes; avisa antes de pasar de ahí. Con el uso de la cuenta ≥ 90 %, no lo lances.
