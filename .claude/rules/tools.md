---
paths:
  - src/episteme/core/engine.py
  - src/episteme/core/errors.py
  - src/episteme/core/activity.py
  - src/episteme/core/args.py
  - src/episteme/core/server.py
---

# Tools MCP

- Todos los tools devuelven `str`: en modo agente, JSON con `json.dumps(..., ensure_ascii=False)`; con `hook_event`, lo que diga `hookmode.py`. Así no hay esquemas de salida que mantener.
- Un error es una `EpistemeError` con el formato `<código>: <qué falló>. <qué hacer>`. Los códigos son seis y no se añaden más: `not_found`, `ambiguous`, `read_only_zone`, `outside_vault`, `invalid_schema` e `invalid_argument`. `EpistemeServer.call_tool` quita el prefijo `Error executing tool <name>:` que pone el SDK; no se toca sin entender por qué existe.
- Estructura de `core/`: `args.py` guarda las anotaciones compartidas y los `ContextVar` `CLIENT` (el cliente MCP que `remember` escribe en `agent`) y `CALLER` (`(cliente, id)` para `messages`). `core/server.py` tiene `EpistemeServer` (convierte los `ToolError`, fija `CLIENT` y `CALLER` durante cada llamada, llama a `_after_call` si sale bien y la registra en la actividad) y `caller_identity`. Los tools y su `register` viven en los repos de cada componente.
