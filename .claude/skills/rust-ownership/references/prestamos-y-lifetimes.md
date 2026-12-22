# Préstamos y lifetimes

Baseline Rust 1.100, edición 2024. Código en [ejemplos.md](ejemplos.md).

## Las tres reglas

Cada valor tiene un único dueño; al salir el dueño de su ámbito se suelta (`Drop`); en cada instante hay muchas `&T` o una sola `&mut T`, nunca ambas.

## Move, `Copy` y `Clone`

- Asignar, pasar o devolver un valor no `Copy` lo mueve; usar el origen es E0382.
- `Copy` (enteros, `bool`, `char`, `&T`, punteros crudos, tuplas y arrays de `Copy`, `struct`/`enum` que lo deriven) duplica bit a bit. `Drop` y `Copy` son excluyentes; `&mut T` no es `Copy`.
- Derivar `Copy` es un compromiso de API: solo tipos pequeños (≤ 2-3 palabras), sin recursos.
- `Clone` es duplicación explícita y a veces cara. `Rc::clone(&x)` / `Arc::clone(&x)` deja claro que es un contador, no una copia profunda.
- Movimiento parcial: se puede mover un campo de un `struct` local y seguir usando los demás, salvo que el tipo implemente `Drop`.
- En firmas: `T` cuando la función necesita el dueño (lo guarda, lo envía a otro hilo, lo consume); `&T`/`&mut T` si solo lo usa; `impl Into<String>` o `impl AsRef<str>` para aceptar `&str` y `String` sin forzar asignaciones.

## Mover fuera de una referencia o índice

`let x = v[0]` con `Vec<String>` falla. Alternativas: `std::mem::take` (deja `Default`), `mem::replace`, `Option::take`, `Vec::swap_remove`/`remove`/`drain`, o consumir con `into_iter()`.

## Reborrow y préstamos disjuntos

- Pasar `r: &mut T` a una función que espera `&mut T` (o escribir `&*r`/`&mut *r`) no mueve `r`: el compilador reborrowea con un lifetime más corto. `r` queda congelada durante la llamada.
- El compilador razona campo por campo en `struct`s propios: `&mut s.a` y `&mut s.b` coexisten. Detrás de un método (`s.a_mut()`) no: toma `&mut s` entero.
- En slices los índices son dinámicos: `split_at_mut`, `split_first_mut`, `chunks_exact_mut` entregan sub-slices disjuntos sin `unsafe` en tu código.

## NLL y elisión

Con NLL (estable desde 2018) un préstamo dura hasta su último uso. Reglas de elisión (referencia de la `Reference`):

1. Cada referencia de entrada sin nombre recibe su propio lifetime.
2. Si hay exactamente uno de entrada, se asigna a todas las salidas.
3. En métodos, el de `&self`/`&mut self` se asigna a las salidas.

Si queda una salida sin determinar, anota: varias entradas y salida prestada (`fn first<'a>(a: &'a str, b: &str) -> &'a str`), `struct`s con referencias e `impl` de tipos con lifetime.

## `'static`

- `&'static str`: referencia válida todo el programa (literales, ítems `static`, `Box::leak`).
- `T: 'static` como cota: `T` no contiene préstamos no `'static`. Lo cumplen los tipos dueños aunque el valor viva microsegundos. Lo piden `thread::spawn` y `tokio::spawn` (`F: Send + 'static`) para que la tarea no retenga referencias a la pila del llamador.

## Edición 2024

- `fn f(x: &T) -> impl Iterator<Item = u8>` captura el lifetime de `x` y de todos los parámetros en alcance. `+ use<>` o `use<T>` lo recorta (≥1.82; en traits ≥1.87). Es la causa más común de «borrowed value does not live long enough» tras migrar.
- Temporales de la expresión final y de `if let`: ver [raii-y-drop.md](raii-y-drop.md).
- Cierres: desde la edición 2021 una closure captura por campos (variables disjuntas de un `struct`). Desde 1.94 la captura alrededor de patrones es más precisa: una closure no-`move` que antes capturaba una variable entera por valor puede capturar ahora una parte por valor y el resto por préstamo. Puede aparecer un error del borrow checker donde antes no, o cambiar el punto en que corre `Drop` (notas de 1.94.0).
- `mismatched_lifetime_syntaxes` (≥1.89, warn): `Iter<'_, T>`, no `Iter<T>` (comprobado: avisa «hiding a lifetime that's elided elsewhere»).

## Problema #3 de NLL y Polonius [nightly]

Devolver un préstamo en una rama y mutar en la otra («buscar en un mapa y devolver `&V`, o insertar si no existe») lo rechaza NLL con E0502 porque extiende el préstamo de la primera rama a toda la función. Polonius alpha está activo por defecto en nightly desde agosto de 2026 (`-Zpolonius=off` lo desactiva) y no es estable a diciembre de 2026. En stable: `m.entry(k).or_default()` o `if m.contains_key(&k) { return &m[&k]; }`. Ver el contraste en [ejemplos.md](ejemplos.md).

## Estructuras autorreferenciales

Un campo que presta de otro no se expresa con lifetimes. Opciones, en orden: índices en lugar de referencias, `Rc`/`Arc`, arenas (`typed-arena`, `bumpalo`), `Pin`. `ouroboros`/`self_cell` existen, pero primero rediseña. Verificado en diciembre de 2026: confirma que los crates sigan mantenidos antes de añadirlos.
