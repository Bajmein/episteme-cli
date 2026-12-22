# pytest, Hypothesis y pruebas de contención

Versiones verificadas en diciembre de 2026: pytest 9.2.0, hypothesis 6.177.3, coverage 7.18.0, anyio 4.16.0, pytest-xdist 3.9.0, syrupy 7.0.4, inline-snapshot 0.38.0. Confirma la versión actual antes de fijarla.

## Pirámide de costes

Aproximadamente 70 % de unitarias puras en memoria (sub-milisegundo), 20 % de integración contra fronteras reales (SQLite en memoria, contenedores efímeros, cliente ASGI con `httpx.ASGITransport`) y 10 % de contrato o extremo a extremo.

## pytest 9

- Configuración en `[tool.pytest]` (TOML nativo: listas, booleanos y enteros reales). Sustituye a `[tool.pytest.ini_options]`.
- `subtests` es un fixture nativo: `with subtests.test(key=name):` aísla cada aserción de un bucle y reporta todos los fallos. El tipo del parámetro es `pytest.Subtests`.
- `strict = true` activa a la vez `strict_config`, `strict_markers`, `strict_parametrization_ids` y `strict_xfail` (comprobado: un marcador con typo aborta la colección). Cualquier ID duplicado también falla.
- Valida rutas de `testpaths` y argumentos de `parametrize` mal formados.

## Fixtures y aislamiento

- Fixture con `yield`: el teardown corre aunque el test lance excepción.
- Combina `tmp_path` (directorio único por test) y `monkeypatch` (restaura entorno y atributos) para que la suite sea reentrante.
- Con `pytest-xdist`, aísla bases de datos y directorios por worker con el fixture `worker_id`.

## Fakes frente a `mock.patch`

- `mock.patch("billing.service.HttpClient")` ata el test a la ruta interna de import: un refactor válido rompe decenas de tests, y un cambio de firma en la dependencia real pasa inadvertido porque `MagicMock` acepta cualquier atributo.
- Un fake en memoria que satisface un `Protocol` del dominio lo verifica `ty` de forma estática, corre en microsegundos y comprueba comportamiento, no interacciones.
- Si un fake no compensa (cliente de terceros enorme), `create_autospec` o `spec=` en el mock al menos rechaza atributos inexistentes.

## Async, paralelismo y benchmarks

- `anyio`: `pytestmark = pytest.mark.anyio` ejecuta sobre `asyncio` (y opcionalmente `trio`) sin puertos TCP. Para `FastAPI` o `Litestar`, prueba con `httpx.ASGITransport`.
- `pytest-asyncio`: fija `asyncio_mode = "auto"` y `asyncio_default_fixture_loop_scope = "function"` para evitar fugas de estado entre tests.
- `pytest -n auto --dist loadscope`: distribuye por núcleos y agrupa por módulo o clase. Exige tests sin estado global compartido.
- `pytest-benchmark`: `benchmark(fn, data)` mide con calentamiento y percentiles; guarda comparativas entre commits en CI para detectar regresiones de latencia.

## Hypothesis

- Describe el dominio con estrategias tipadas (`st.text`, `st.integers`, `st.decimals`, `@st.composite`). Al fallar, reduce (shrinking) al contraejemplo mínimo y lo guarda en `.hypothesis/examples`.
- Invariantes esenciales: round-trip (`decode(encode(x)) == x`), idempotencia (`normalize(normalize(x)) == normalize(x)`), oráculo (`fast(x) == reference(x)`) y propiedades algebraicas (conmutatividad, monotonía, conservación de totales).
- `RuleBasedStateMachine`: secuencias aleatorias de operaciones sobre el sistema real frente a un modelo simple en memoria (cachés, colas acotadas, máquinas de estado de negocio).
- Usa `st.characters(exclude_categories=("Cs",))` para excluir surrogates. El alias antiguo `blacklist_categories` no figura ya en la firma de `st.characters` (6.177.3) y, aun así, se aceptó sin aviso al comprobarlo: no lo uses.
- Estrecha con `isinstance` (con `not isinstance(x, bool)` si esperas `int`), nunca con conversiones frágiles como `int(str(x))`.

## Snapshots y mutación

- `syrupy` o `inline-snapshot`: salidas estructuradas complejas (JSON de APIs, diagnósticos de CLI, nodos AST) contra instantáneas en Git. `inline-snapshot` deja la expectativa junto al test y su actualización se audita en la revisión.
- `mutmut` o `cosmic-ray`: una cobertura de líneas del 95 % puede esconder `assert result is not None`. Introducen defectos controlados (`<` por `<=`, constantes, ramas eliminadas) y miden el mutation score. Córrelas periódicamente en módulos críticos (facturación, permisos, parsers), no en cada push.

## Carreras en free-threading (`3.14t`, `3.15t`)

Con `PYTHON_GIL=0`, sincroniza el arranque de N hilos con `threading.Barrier(N)` y ejecuta bucles de estrés sobre estructuras compartidas, cachés y contadores. Una carrera invisible bajo el GIL suele aparecer en menos de 100 ms. Ver el ejemplo en [ejemplos.md](ejemplos.md); la lógica de concurrencia en sí es de `python-concurrency`.
