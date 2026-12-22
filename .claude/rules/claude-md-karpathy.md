# Pautas de código (estilo Karpathy)

Adaptadas del `CLAUDE.md` de `forrestchang/andrej-karpathy-skills` (MIT), que recoge lo que
Karpathy observó de los errores de los LLM al programar. Prefieren la cautela a la velocidad: en
tareas triviales, usa el criterio. Si chocan con el `CLAUDE.md` o las reglas de un proyecto,
mandan esos.

## 1. Pensar antes de programar

**No supongas en silencio. No escondas la confusión. Muestra los tradeoffs.**

- Di tus supuestos antes de implementar. Si dudas y la decisión es de kenno, pregunta.
- Si el pedido admite varias lecturas, nómbralas; no elijas una sin decirlo.
- Si hay una vía más simple, dilo. Contradice a kenno cuando haga falta.
- Si algo no está claro, para, di qué es lo que no cuadra y pregunta.

## 2. Simplicidad primero

**El mínimo código que resuelve el problema. Nada especulativo.**

- Nada que no se haya pedido: ni funciones, ni abstracciones de un solo uso, ni
  configurabilidad o «flexibilidad» extra.
- Sin manejo de errores para casos imposibles.
- Si escribiste 200 líneas y caben en 50, reescríbelas. La prueba: ¿un senior diría que está
  sobrecomplicado?

## 3. Cambios quirúrgicos

**Toca solo lo necesario. Limpia solo lo que ensuciaste tú.**

- No «mejores» el código, los comentarios ni el formato de al lado. No refactorices lo que
  funciona. Respeta el estilo existente aunque harías otra cosa.
- El código muerto ajeno se menciona, no se borra (salvo que lo pidan).
- Lo que tu cambio dejó huérfano (imports, variables, funciones), sí lo quitas.
- La prueba: cada línea cambiada responde directamente al pedido.

## 4. Ejecución guiada por objetivos

**Define criterios de éxito. Itera hasta verificarlos.**

- Convierte la tarea en una meta comprobable: «arregla el bug» → un test que lo reproduce y
  luego pasa; «agrega validación» → tests de entradas inválidas que pasan; «refactoriza X» →
  los tests pasan antes y después.
- En tareas de varios pasos, un plan breve con su verificación por paso:
  `1. [paso] → verify: [comprobación]`.

---

Funcionan si: los diffs traen menos cambios innecesarios, hay menos reescrituras por
sobrecomplicar y las preguntas llegan antes de implementar, no después del error.
