---
name: agentic-swarm
description: "Enjambre de trabajadores con nombre y un verificador que se coordinan en un tablero compartido (portada del /swarm de agy). Para tareas anchas que se parten limpio por archivos, paquetes, repos o preguntas (p. ej. una tanda de módulos disjuntos desde /build). Para un solo problema difícil o muy acoplado, /agentic-boost."
argument-hint: "<tarea y cómo comprobarla>"
---
# /agentic-swarm

Tarea: `$ARGUMENTS`. Esta conversación es el **coordinador**: nombra el enjambre, reparte, y **no hace el trabajo técnico** para quedar libre de responder a kenno.

1. **Parte el trabajo** en piezas que no se pisen: cada trabajador es dueño de archivos o paquetes distintos. Nombres cortos (`@parser`, `@docs`) o grupo numerado (`@fix-1`…`@fix-4`).
2. **Brief público de cada trabajador:** qué posee, qué no debe tocar y qué es «hecho» (incluido el comando de verificación). Cada uno parte con contexto limpio y no ve a los demás.
3. **Lanza con `Agent`** en una sola respuesta, en segundo plano, `model: "sonnet"`. Los que editan: `isolation: "worktree"` y el tipo de agente de edición del proyecto (no `general-purpose`). Solo lectura: sin worktree.
4. **Tablero:** mantén `<scratchpad>/swarm-<nombre>.md` con una fila por trabajador (estado: trabajando / esperando / retirado, último aviso) y los resultados que lleguen. Los trabajadores no se escriben entre sí: todo pasa por ti (`SendMessage` para reanudar a uno).
5. **Verificador:** uno por cada 2 a 4 trabajadores; lee los diffs, corre los tests y devuelve los problemas al trabajador que los causó.
6. **Cierra** con los diffs integrados, el resultado de la verificación y lo pendiente. Retirar un trabajador es definitivo: que antes deje sus cambios aterrizados.

Cada trabajador es un agente completo: un enjambre gasta cuota mucho más rápido que una sola conversación; con el uso ≥ 90 %, no lo lances. Si necesitas que los agentes se coordinen entre sí a mitad de trabajo, esta skill no lo hace en vivo (no hay tablero interactivo como en agy).
