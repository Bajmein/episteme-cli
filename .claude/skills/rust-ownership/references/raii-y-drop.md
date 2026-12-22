# RAII y Drop

Un recurso (memoria, fichero, socket, lock, transacción) se adquiere al construir el valor y se libera en su `Drop`, en todos los caminos: `?`, retornos tempranos y pánicos con *unwinding* (no con `panic = "abort"`). `Drop::drop(&mut self)` no se llama a mano: `drop(valor)` consume el valor, o sale del ámbito.

## Orden de Drop

- Variables locales: inverso al de declaración.
- Campos de un `struct`, elementos de tupla y de `Vec`: en el orden de declaración (tras el `Drop` del propio struct).
- Temporales: al final de la sentencia que los creó.
- `let _ = expr;` suelta de inmediato; `let _x = expr;` mantiene vivo hasta el final del ámbito. Diferencia crítica con guards de `Mutex`: `let _ = m.lock().unwrap();` es error de rustc (`let_underscore_lock`, deny por defecto).
- Un tipo con `Drop` no permite mover campos fuera de él.

## Edición 2024

- Los temporales de la expresión final del bloque se sueltan antes que los locales (`tail_expr_drop_order`): `m.lock().unwrap().len()` como última expresión, con `m` local, da E0597 en 2021 y compila en 2024.
- Los de un `if let` se sueltan antes de entrar al `else` (`if_let_rescope`): sin bloqueo fantasma de `MutexGuard` o `RefMut`.

## Evitar el Drop

`mem::forget`, `ManuallyDrop<T>` y `Box::leak` evitan el `Drop`: es seguro (no hay UB), pero filtra recursos. `ManuallyDrop` sirve para suprimirlo de forma controlada (FFI, buffers propios). No dependas de `Drop` para la corrección: no corre con `panic = "abort"`, `process::exit`, `mem::forget` ni ciclos de `Rc`.

## `DropGuard` (≥1.100)

`std::mem::DropGuard::new(valor, |v| …)` ejecuta la clausura al soltarse; `DropGuard::dismiss(guard)` la cancela y devuelve el valor. Es *rollback* sin tipo nuevo ni el crate `scopeguard`. Ejemplo en [ejemplos.md](ejemplos.md) (`commit_or_rollback`).

## Guards con `commit(self)`

Un guard de transacción cuyo `commit(self)` consume el estado impide usarlo después y deja el `Drop` como rollback. Se guarda con `let _g`, nunca con `let _`.

## `Drop` y `async`

`drop` es síncrono. Un recurso que necesita I/O asíncrono al cerrar exige `async fn close(self)` explícito; el `Drop` queda como red de seguridad.
