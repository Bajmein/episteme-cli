# Iteradores, aritmética exacta y fechas

## Iterables e iteradores

- Iterable: `__iter__` devuelve un iterador nuevo cada vez. Iterador: tiene cursor, `__next__`, `__iter__` devuelve `self` y se agota tras una pasada.
- `yield from sub` (PEP 380) reenvía `.send()`, `.throw()` y `.close()` al subgenerador.
- Función que acepta `Iterable[T]` y recorre dos veces (o llama a `len()`) falla en silencio con un generador o un `map`: anota `Sequence[T]`/`Collection[T]`, o materializa una vez con `list(xs)` al entrar.

## itertools y strict

- `islice` recorta sin materializar; `chain.from_iterable` aplana perezosamente; `groupby` solo agrupa adyacentes (ordena antes).
- `batched(it, n, *, strict=False)` (`≥3.12`; `strict` `≥3.13`): tuplas de tamaño `n`; con `strict=True` el último lote incompleto lanza `ValueError`.
- `zip(..., strict=True)` y, desde `≥3.14`, `map(f, *its, strict=True)`: `ValueError` si las longitudes difieren. Ruff `B905` cubre `zip` y `map`.

## Unpacking en comprensiones (`≥3.15`, PEP 798)

`[*xs for xs in nested]`, `{*xs for xs in nested}`, `{**d for d in dicts}` y `(*xs for xs in nested)`. En listas y sets evita el doble `for`; en la expresión generadora equivale a `yield from xs` y mantiene O(1) de memoria. En diccionarios, la última clave repetida gana.

## Aritmética exacta

- `decimal.Decimal`: dinero, impuestos, tipos de cambio, facturación. Se construye desde `str` o `int`. Redondeo con `quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)` o el de la norma contable.
- `Decimal(0.1)` conserva el error binario de `float`; `Decimal("0.1")` no.
- `math.integer` (`≥3.15`, PEP 791) reúne `comb`, `factorial`, `gcd`, `isqrt`, `lcm`, `perm` y acepta cualquier objeto con `__index__`. `int(math.sqrt(n))` pierde precisión sobre enteros grandes (> 2^53).

## Fechas

- Guarda e intercambia en UTC: `datetime.now(UTC)` (`from datetime import UTC`).
- Convierte solo para mostrar: `dt.astimezone(ZoneInfo("Europe/Madrid"))`.
- Un `datetime` naive no se compara ni resta con uno aware (`TypeError`) y causa errores en cambios de horario (DST). Ruff `DTZ` los detecta.
