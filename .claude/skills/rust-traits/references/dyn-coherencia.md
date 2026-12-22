# Traits: coherencia, dyn compatibility y composición

## Despacho estático frente a dinámico

| | Genérico (`T: Trait`, `impl Trait`) | `dyn Trait` |
|---|---|---|
| Despacho | Monomorfización, inlineable | Puntero a vtable, sin inline |
| Código | Una copia por tipo (binario y compilación mayores) | Una copia |
| Colección heterogénea | No | Sí (`Vec<Box<dyn Trait>>`) |
| Restricciones | Casi ninguna | El trait debe ser dyn compatible |

- Enum si el conjunto es cerrado y lo controlas (exhaustivo, sin heap, más rápido). `dyn` si es abierto (plugins). Genérico en rutas calientes. `enum_dispatch` solo si medir señala a `dyn`.
- Función pública genérica fina que convierte y delega en una interna con `&dyn Trait` (como `std::fs::read` con `AsRef<Path>`): menos código monomorfizado.
- `Box<dyn Trait>` no es un `Trait` por sí solo: para que `&T`, `&mut T`, `Box<T>` y `Arc<T>` lo sean, implementa el trait para ellos con `T: ?Sized` y delega (como `Read`, `Write`, `Iterator`).

## Dyn compatibility

Un trait es dyn compatible si:

- sus supertraits también lo son y `Sized` no es supertrait;
- ningún método devuelve o recibe `Self` como tipo ni tiene genéricos de tipo propios, salvo con `where Self: Sized` (un receptor `self` por valor sí es compatible, aunque no se pueda llamar sobre `dyn`); receptores válidos: `&self`, `&mut self`, `Box<Self>`, `Rc<Self>`, `Arc<Self>`, `Pin<P>` con `P` uno de ellos;
- no tiene funciones asociadas sin receptor (salvo `where Self: Sized`);
- no tiene constantes asociadas ni GATs;
- no usa `async fn` ni `-> impl Trait` en métodos sin `where Self: Sized`.

`where Self: Sized` saca un método de la vtable sin romper el trait. Si el trait es público, guárdalo con `fn _assert(_: &dyn Trait) {}`: añadir un método genérico después rompe a los usuarios sin aviso.

Otras reglas:

- `Box<dyn Trait>` es `Box<dyn Trait + 'static>`; en `&'a dyn Trait` es `'a`. Para préstamos, `Box<dyn Trait + 'a>`.
- `Send` y `Sync` no se heredan: `Box<dyn Trait + Send>`, o `trait Job: Send`. Es la causa habitual de errores al llevar un `dyn` a un hilo o a `tokio::spawn`.
- Upcasting `dyn Sub` a `dyn Super` estable desde ≥1.86 en `&`, `&mut`, `Box`, `Rc`, `Arc` y punteros crudos. Antes, un `as_super(&self)` por subtrait. Con `Any` como supertrait da `downcast_ref`.
- `dyn Any` y `downcast_ref::<T>()` exigen `'static`; úsalo en bordes (plugins, errores), no en lugar de un enum.

## Coherencia y orphan rule

- A lo sumo un impl por par trait/tipo. Se puede implementar `Trait for Tipo` solo si el trait o el tipo es local (o un parámetro de tipo local en ciertas posiciones).
- Salidas: (a) newtype local (`Deref` o `AsRef` solo si es una vista); (b) trait local o extension trait; (c) mover el impl al crate dueño.
- Blanket impl (`impl<T: Display> MyTrait for T`): todo tipo futuro que cumpla el bound lo recibe y tus usuarios ya no pueden implementar `MyTrait` para sus tipos `Display`. En una librería, añadirlo es cambio incompatible (`cargo semver-checks`).
- `impl Trait for Vec<T>` en una librería deja sin impl a los tipos que no controlas: ofrece un blanket sobre `IntoIterator` o un extension trait.
- Especialización (`specialization`, `min_specialization`): [nightly]; no hay equivalente estable general. Se rodea con un trait auxiliar, `Any` y despacho manual, o un enum.
- `#[diagnostic::on_unimplemented]` (≥1.78): mensaje propio cuando falta un impl de un trait de librería con bounds difíciles.
- Métodos requeridos al mínimo (`Iterator` exige solo `next`); los por defecto se escriben sobre ellos. Supertrait = composición de requisitos, no herencia de código.

## Composición sobre herencia

- Decorador: `struct Logger<N> { inner: N }` delega explícito; `derive_more` o `delegate` si el boilerplate pesa.
- `Deref` no es herencia. `Deref<Target = Base>` en `Derived` confunde la resolución de métodos, no cumple `T: Base` y filtra la API interna. Es para punteros inteligentes y vistas (`Box`, `Vec` a `[T]`, `String` a `str`).
- Sealed trait: supertrait en un módulo privado (`mod sealed { pub trait Sealed {} }`, `pub trait Codec: sealed::Sealed`). Permite añadir métodos sin romper semver; documéntalo. Evita el método oculto con `#[doc(hidden)]`: aparece en rustdoc.
- Extension trait: sufijo `*Ext`, el usuario importa el trait; impleméntalo sobre `str` y `[T]` (no `&str` ni `Vec<T>`) para cubrir referencias por autoderef. Añade métodos, no cambia impls de traits ajenos. Con supertrait sellado, terceros no chocan con tus nombres futuros.
- Trait pequeño (un motivo de cambio) y struct de datos aparte, en lugar de jerarquías.
