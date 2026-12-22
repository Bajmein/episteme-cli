---
name: agentic-teamwork
description: "Equipo multiagente para proyectos largos de varios hitos (portada del /teamwork de agy): entrevista de alcance, aprobación del encargo, ejecución autónoma por hitos con exploradores, trabajadores y compuertas adversariales (crítico, retador, auditor). Para un proyecto sin plan aprobado; si ya hay un plan por módulos (p. ej. REDESIGN-PLAN.md), /build, y para una tarea suelta, /agentic-boost o /agentic-swarm."
argument-hint: "<objetivo del proyecto>"
---
# /agentic-teamwork

Objetivo: `$ARGUMENTS`. Para proyectos de horas o días; para algo chico, trabaja directo.

**Fase 1, entrevista de alcance** (como `/grill-me`): alcance, requisitos, cómo se verificará cada uno, criterios de aceptación y carpeta del proyecto. Principio: *qué, no cómo*. Termina con un **encargo** escrito (archivo en el scratchpad, o la carpeta del proyecto si kenno la fija) y espera su aprobación antes de seguir.

**Modo de integridad** (según lo que kenno descarte): `development` (por defecto: solo marca salidas inventadas y fachadas), `demo` (además, sin copiar lógica central de código abierto, sin delegar lo central a herramientas externas y sin leer el código de los tests para deducir lo esperado) y `benchmark` (implementación independiente desde cero, solo biblioteca estándar).

**Fase 2, ejecución autónoma** por hitos, con subagentes (`model: "sonnet"`):
- **Sentinel** (tú): enrutas, publicas el avance y haces la revisión final.
- **Orquestador de proyecto:** descompone el encargo en hitos y pasa la posta al siguiente al cerrar cada uno.
- **Exploradores** (solo lectura) investigan y comparan opciones; **trabajadores** construyen, refactorizan y escriben tests, un archivo a la vez por trabajador y en worktree si editan.
- **Compuertas por hito:** *Crítico* (corrección, robustez, estilo), *Retador* (casos borde y entradas adversas), *Auditor* (cumple el modo de integridad; los tests salen de comandos reales). Al final, *Auditor de éxito* hace la prueba extremo a extremo antes de presentar.
- Lleva tres archivos vivos: encargo, plan del proyecto y avance.

Avisa del uso de la cuenta: a partir del 90 %, lleva el hito en curso a un punto estable y guarda el estado.
