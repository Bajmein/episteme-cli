---
name: agentic-goal
description: "Modo objetivo (portada del /goal de agy): trabajar en autonomía, sin pausas intermedias, hasta verificar que el objetivo está cumplido con evidencia real. Para tareas largas: migraciones, arreglos masivos de tests."
argument-hint: "<objetivo con criterios verificables>"
disable-model-invocation: true
---
# /agentic-goal

Objetivo: `$ARGUMENTS`. Solo uno activo por conversación: uno nuevo cancela el anterior.

1. **Registra el objetivo** y su lista de entregables. Si no trae criterios verificables (tests de tal paquete en verde, build con salida 0, umbral de un benchmark), deriva los tuyos y dilos en una línea; no preguntes salvo que falte lo esencial.
2. **Sigue trabajando** sin detenerte en pasos intermedios. Espera a los subagentes o tareas en segundo plano de los que dependas.
3. **Autoauditoría antes de cerrar:** relee el pedido original y asocia cada entregable con evidencia concreta (contenido de archivos, salida de tests, logs de build), no con esfuerzo supuesto. Si falta alguno, vuelve al paso 2.
4. **Cierra** diciendo qué se verificó y con qué comando. Si kenno pide parar, márcalo «cancelado» y termina el turno normal.

Límites: no hay tope de iteraciones, pero aplican los permisos de siempre y el aviso de límite de uso de la cuenta (a partir del 90 %, llévalo a un punto estable y avisa). Para cambios grandes, haz antes plan mode o `/grill-me` y entrega el plan aprobado a `/agentic-goal`.
