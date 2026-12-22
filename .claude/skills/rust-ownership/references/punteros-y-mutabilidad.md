# Punteros inteligentes y mutabilidad interior

## Punteros

| Tipo | Dueño | Hilos | Coste | Cuándo |
|---|---|---|---|---|
| `Box<T>` | único | `Send` si `T` | 1 asignación | Tipos recursivos, `Box<dyn Trait>`, mover un valor grande sin copiarlo |
| `Rc<T>` | compartido | no `Send`/`Sync` | contador no atómico | Propiedad compartida en un hilo (árboles, grafos, UI) |
| `Arc<T>` | compartido | `Send + Sync` si `T` | contador atómico | Compartir entre hilos o tareas; datos de solo lectura |
| `Weak<T>` | no posee | como `Rc`/`Arc` | - | Referencia al padre; cachés; romper ciclos |

- `Box<dyn Trait>` es un puntero gordo (dato + vtable). `Box<[T]>` y `Box<str>` no tienen capacidad sobrante (`into_boxed_slice()`).
- `Rc`/`Arc` son inmutables salvo con `get_mut`/`make_mut` (copia al escribir si hay más dueños) o mutabilidad interior. `Arc<str>`/`Rc<[T]>` evitan la capacidad extra de `String`/`Vec` en datos compartidos de solo lectura. `try_unwrap` recupera el valor si queda un dueño.
- Cada clon de `Arc` y cada drop cuestan una operación atómica.
- `Arc<Mutex<T>>` es el patrón de estado compartido entre hilos, pero con `std::thread::scope` muchas veces no hace falta `Arc`: los hilos prestan datos locales.
- Ciclos: `Rc` hacia abajo, `Weak` hacia arriba; `Weak::upgrade()` devuelve `Option<Rc<T>>`. Alternativa: índices en un `Vec` o una arena.

## Mutabilidad interior

Mutar tras `&T` es seguro si la estructura impone el aliasing. Todo se construye sobre `UnsafeCell<T>`; mutar memoria tras `&T` fuera de un `UnsafeCell` es UB.

| Tipo | Hilos | Comprobación | Para |
|---|---|---|---|
| `Cell<T>` | no `Sync` | ninguna (copia dentro/fuera) | Contadores y banderas `Copy`; `Cell::update` (≥1.88) |
| `RefCell<T>` | no `Sync` | en ejecución: pánico `BorrowMutError` | Un hilo con grafo de propiedad dinámico |
| `OnceCell<T>` / `LazyCell<T>` | no `Sync` | escritura única (≥1.70 / ≥1.80) | Valor calculado una vez por instancia |
| `OnceLock<T>` / `LazyLock<T>` | `Sync` | escritura única atómica (≥1.70 / ≥1.80) | Estáticos inicializados una vez |
| `Mutex<T>` / `RwLock<T>` | `Sync` | bloqueo | Estado mutable entre hilos |
| `Atomic*` | `Sync` | operaciones atómicas | Contadores y banderas simples |

- `get`/`get_mut`/`force_mut` de `LazyCell`/`LazyLock` (≥1.94) inspeccionan sin forzar (comprobado que compilan en 1.100.1).
- `static mut` no se usa: en 2024 `&`/`&mut` a un `static mut` es error (`static_mut_refs`, comprobado). Usa `LazyLock<Mutex<T>>`, `AtomicXxx` u `OnceLock`.
- `Rc<RefCell<T>>` es último recurso. Antes: índices en un `Vec` (o `slotmap`), `&mut` hacia abajo, mensajes.

## APIs de 1.100

- `Box::map`, `Rc::map`, `Arc::map` (funciones asociadas): transforman el contenido de un puntero ya asignado. En 1.100.1 `Box::map` conserva la asignación; `Rc::map`/`Arc::map` la conservan con contador fuerte 1 y reservan un bloque nuevo si está compartido. El contrato no está documentado.
- API de allocators estable (`Allocator`, `Global`, `Box::new_in`, `Vec::new_in`): arenas y control de memoria en sistemas.

Código verificado:

```rust
use std::rc::Rc;
use std::sync::Arc;

// >=1.100: associated functions, `Box::map(b, f)`, not methods
pub fn boxed() -> Box<u32> {
    Box::map(Box::new(1u8), |x| u32::from(x) + 1)
}

pub fn rc() -> Rc<u32> {
    Rc::map(Rc::new(1u8), |x| u32::from(*x) + 1)
}

pub fn arc() -> Arc<u32> {
    Arc::map(Arc::new(1u8), |x| u32::from(*x) + 1)
}
```

Verificado en diciembre de 2026 con Rust 1.100.1; confirma la versión actual de `slotmap`, `typed-arena` y `bumpalo` antes de añadirlos.
