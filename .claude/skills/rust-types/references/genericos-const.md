# Genéricos, tipos asociados, GATs y const generics

Verificado en diciembre de 2026 con Rust 1.100.1 (edición 2024). Confirma la versión actual antes de fiarte de una marca `[nightly]`.

## Genéricos y bounds

- Un genérico se monomorfiza: una copia por combinación concreta. Coste en binario y tiempo de compilación; ganancia: sin indirección.
- `where` si hay más de dos bounds, bounds sobre tipos asociados (`where I::Item: Display`) o sobre tipos que no son parámetros (`where Vec<T>: Clone`). Si `&'a T` aparece en la firma, `T: 'a` se deduce.
- `T: ?Sized` en funciones que solo ven `&T` (`fn len<T: AsRef<[u8]> + ?Sized>(x: &T)`): acepta `str`, `[U]` y `dyn Trait`.
- Bounds en el struct: no los pongas salvo que la definición los exija; obligan a todos los impls y quitarlos después es incompatible. `derive` ya añade los bounds en cada impl.
- `T: 'static` significa «sin préstamos no estáticos», no «vive para siempre». `String` y `Vec<u32>` son `'static`. `thread::spawn` y `tokio::spawn` lo exigen; `thread::scope` solo exige `Send`.
- HRTB: `F: for<'a> Fn(&'a str) -> &'a str` vale para cualquier lifetime. Con un lifetime ordinario (`fn apply<'a, F: Fn(&'a str) -> &'a str>`) elige el llamador y la función no puede invocar `f(&local)`. `Fn`, `FnMut` y `FnOnce` ya aplican elisión: escribe `for<'a>` solo en traits propios o con lifetimes enlazados (`for<'de> Deserialize<'de>`).
- `impl<T: Foo> From<T> for Bar` choca con otros `From` de `Bar` y con `impl<T> From<T> for T`. Usa impls por tipo concreto, un trait local o `TryFrom`.
- Parámetros por defecto (`struct W<T = String>`): permiten añadir un parámetro sin romper, pero la inferencia no usa el default.
- Para colecciones, acepta `impl IntoIterator<Item = T>` antes que `Vec<T>` o `&[T]`.
- Sobregeneralizar (tres parámetros y cinco bounds para un solo uso) es sobreingeniería: tipos concretos primero, generaliza con el segundo uso real.

## Tipo asociado o parámetro del trait

- Un único tipo relacionado por implementador: tipo asociado (`Iterator::Item`, `Deref::Target`). Inferencia unívoca.
- Varios para el mismo implementador: parámetro (`From<T>`, `Add<Rhs>`, `PartialEq<Rhs>`).
- `trait Source { type Item: Debug + Send; }` fija bounds; `Iterator<Item = u32>` fija el tipo.
- Constantes asociadas (`const NAME: &'static str;`) son estables, pero el trait deja de ser dyn compatible.
- `[nightly]`: tipos asociados con valor por defecto (`associated_type_defaults`) y `type Fut = impl Future` (TAIT, `type_alias_impl_trait`). En estable: declara el tipo en cada impl, nombra el tipo, `Box<dyn ..>` o RPITIT.

## GATs (≥1.65)

Tipo asociado con parámetros propios (lifetime, tipo o const). Caso canónico: el *lending iterator*, donde cada elemento toma prestado del iterador (ver el primer ejemplo de `ejemplos.md`). Otro uso: familia de punteros (`type Pointer<T>`) para abstraer `Rc` frente a `Arc`.

- `Iterator` de la std no puede expresarlo: su `Item` no depende del préstamo de `next`.
- Declara `where Self: 'a` en los GATs de lifetime; sin él el compilador lo exige casi siempre.
- No son dyn compatibles. Los bounds con GATs piden a veces anotaciones largas (`for<'a> I::Item<'a>: Debug`).
- Si `chunks`, `windows` o un iterador sobre índices resuelven el caso, no uses un GAT.

## Const generics

Estables desde 1.51 (`min_const_generics`) para enteros, `bool` y `char`.

- `const N: usize` en funciones, structs, enums, traits e impls. Típico: `[T; N]`, `Matrix<R, C>`, buffers de capacidad fija sin heap.
- Argumentos válidos: literales, constantes, `{ N }` y expresiones entre llaves **sin** parámetros genéricos (`{ 2 * 8 }`). `{ N + 1 }` y `[T; N * 2]` con `N` genérico no son estables.
- `[nightly]`: `generic_const_exprs` (incompleto, con problemas de solidez conocidos; el compilador avisa de que no es compatible con el nuevo trait solver); la línea actual son los *generic const arguments* (`gca_const_items`, `gca_min_const_items`). `adt_const_params` y `unsized_const_params` (`&'static str`, enums y structs como parámetro const) también.
- Alternativas estables a la aritmética: dos parámetros (`N`, `M`) validados con `const { assert!(M == N + 1) }`; un slice o `Vec` si el tamaño derivado no tiene que ser estático; `typenum` solo en librerías numéricas o criptográficas con memoria estática. Para parámetros no enteros: un trait con constante asociada o un tipo marcador.
- Inline const (≥1.79): `[const { None }; N]` inicializa un array de un tipo que no es `Copy`; `const { assert!(N > 0) }` valida el parámetro. Solo se evalúa al instanciar: si nadie instancia `Ring<_, 0>`, no hay error.
- Inferencia: `N` sale del array (`sum([1, 2, 3])`) o del tipo de retorno; `std::array::from_fn` toma el tamaño del tipo esperado. `[u8; _]` infiere también la longitud (≥1.89).
- Cada valor de `N` monomorfiza. Si `N` solo se conoce en ejecución: `Vec` o slice.
