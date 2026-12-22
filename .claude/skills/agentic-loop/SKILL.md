---
name: agentic-loop
description: "Repite un prompt o un comando cada cierto intervalo (/agentic-loop 5m revisa el deploy) o, sin intervalo, al ritmo que decida el agente. Úsala cuando pidan repetir una tarea, vigilar un estado o consultar algo cada cierto tiempo («revisa el CI cada 5 minutos», «sigue mirando hasta que termine»). No es para tareas de una sola vez."
argument-hint: "[intervalo] <prompt o /comando>"
---
# /agentic-loop

La entrada es el texto que sigue a `/agentic-loop`: `$ARGUMENTS` (si ves la variable sin sustituir, tómalo del mensaje del usuario).

## 1. Interpretar la entrada

Aplica la primera regla que encaje:

1. **Intervalo al principio:** el primer término es un número con `s`, `m`, `h` o `d` (`5m /revisar`). El resto es la tarea.
2. **Intervalo al final:** termina en «cada 20m», «cada 5 minutos», «every 2 hours». Quítalo; lo demás es la tarea. Solo cuenta si expresa tiempo: «revisa cada PR» no lleva intervalo.
3. **Sin intervalo:** toda la entrada es la tarea y el ritmo lo eliges tú.

Si la tarea queda vacía, muestra `Uso: /agentic-loop [intervalo] <prompt o /comando>` y termina.

Condición de fin: la que dé el usuario («hasta que pase», «3 veces») o la que se deduzca de la tarea (el deploy terminó, el PR se fusionó). Si no hay ninguna, sigue hasta que el usuario lo pare.

## 2. Elegir cómo esperar

Usa la primera opción que tu entorno ofrezca de verdad; mira tus herramientas, no supongas:

1. **Programador de la sesión** (tarea periódica, temporizador o despertador que te vuelve a enviar un prompt). Con intervalo, crea una tarea periódica; sin intervalo, un aviso único que renuevas en cada vuelta. Después de programar, termina el turno.
2. **Comando en segundo plano que te avisa al terminar:** lanza la espera (`sleep <segundos>`) y termina el turno; al llegar el aviso, haz la siguiente vuelta.
3. **Espera en primer plano:** `sleep` en la terminal, en tramos más cortos que el tiempo máximo por comando. Avisa de que la sesión queda ocupada mientras dure.
4. **Nada de lo anterior:** dilo, haz una sola vuelta y no finjas que el bucle sigue.

No crees tareas del sistema (cron, systemd) ni procesos que sobrevivan a la sesión, salvo que el usuario lo pida. Si el programador no admite el intervalo exacto (p. ej. `90m` en cron, o segundos), usa el más cercano y dilo antes de programar.

## 3. Empezar

1. Si ya hay un bucle activo con la misma tarea, no lo dupliques: reemplázalo.
2. Programa la repetición si tu opción es una tarea periódica.
3. Confirma en una línea: tarea, ritmo, condición de fin y cómo pararlo (con su id, si lo hay).
4. **Haz la primera vuelta ya**, sin esperar al primer intervalo.

El prompt programado debe bastarse solo: tarea literal, ritmo, condición de fin, id y número de vuelta si hay tope. Debe pedir «una vuelta del bucle existente», para que no cree otro.

## 4. Cada vuelta

1. Ejecuta la tarea. Si es un `/comando`, invócalo; si no puedes, sigue las instrucciones de su archivo.
2. Consulta el estado real cada vez; no repitas el resultado anterior.
3. Informa solo de lo que cambió. Si todo sigue igual, una línea.
4. Comprueba la condición de fin. Si se cumple, ve al paso 5. Si no, espera la siguiente vuelta; sin intervalo, elige la espera y di por qué en una frase.

**Ritmo sin intervalo:** ajústalo a la velocidad a la que cambia lo que miras. Para algo que tarda unos 8 minutos, una consulta a los 8, no ocho de uno. Entre 1 y 60 minutos; si no hay una señal clara, 20 o 30. Si algo ya te avisará al terminar, no lo consultes: deja solo una espera larga de respaldo.

**Vueltas que se solapan:** si una dura más que el intervalo, no acumules las atrasadas; haz una y sigue.

## 5. Parar

- Para cuando se cumpla la condición de fin, se alcance el tope o el usuario lo pida.
- Para también si la misma vuelta falla tres veces seguidas por la misma causa, o si hace falta una decisión del usuario: explica qué pasó.
- Cancela lo programado y las esperas pendientes de este bucle, y solo de este. Comprueba que ya no están.
- Cierra con el resultado final, cuántas vueltas hubo y por qué terminó.

## Límites

Repetir una tarea no amplía los permisos: lo destructivo o visible para otros (borrar, publicar, hacer push, enviar mensajes) necesita la misma autorización que fuera del bucle. El bucle vive en la sesión: si se cierra, se acaba. Dilo al empezar si el intervalo es de horas o días.
