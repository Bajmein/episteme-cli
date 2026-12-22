---
name: agentic-boost
description: "Razonamiento profundo multiagente bajo demanda (portada del /boost de agy) para problemas difíciles: causa raíz, condiciones de carrera, optimizaciones, refactors muy acoplados. Divide, asigna a subagentes y verifica en varias rondas."
argument-hint: "<tarea concreta y difícil>"
---
# /agentic-boost

Tarea: `$ARGUMENTS` (pásala literal a los subagentes, con el contexto necesario: no ven esta conversación).

1. **Estrategia.** Decide si es *implementación* (DeepCoder) o *análisis de causa raíz* (DeepInvestigator; sin modificar código si el pedido lo dice).
2. **Primera pasada.** Un subagente explora, implementa o traza la causa y corre los tests del proyecto y los casos borde.
3. **Rondas de mejora.** Subagentes nuevos revisan los requisitos por su cuenta, intentan romper o encontrar huecos en lo anterior, corrigen y repiten los tests.
4. **Verificación independiente.** Tú compruebas el código y los resultados contra cada requisito (lectura directa, no el resumen del subagente). Si queda un hueco, otra ronda.
5. **Entrega** un resumen conciso de lo verificado: cambios, resultados de tests, hallazgos de causa raíz.

Reglas: subagentes con `model: "sonnet"` (Sonnet 5.5, esfuerzo medio); los que editan, en worktree (`isolation: "worktree"`) y con el tipo de agente que el proyecto defina para eso, no `general-purpose`; los de solo lectura, sin worktree. Gasta mucho: con el uso de la cuenta ≥ 90 %, no lo lances. Para trabajo ancho que se parte limpio, usa `/agentic-swarm`; para proyectos de varios hitos, `/agentic-teamwork`.
