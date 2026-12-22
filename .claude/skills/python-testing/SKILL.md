---
name: python-testing
description: "Pruebas y calidad en Python: pytest (fixtures, fakes, subtests, xdist), Hypothesis, EDD con agentes, ruff/ty/coverage, workflows de GitHub Actions y perfilado (Tachyon, tracemalloc, pdb -p). Úsala al escribir tests, configurar CI o medir rendimiento. No cubre tipos (python-typing) ni pyproject/uv (python-architecture)."
paths:
  - "**/*.py"
  - "**/pyproject.toml"
  - "**/.github/workflows/*.yml"
---

# python-testing

Escribir y mantener pruebas herméticas (pytest, Hypothesis, snapshots), el bucle de verificación para agentes (EDD), la calidad en CI (ruff, ty, cobertura, workflows) y el perfilado con medición real.
Principio rector: un agente no tiene intuición de runtime; su única fuente de verdad es la salida de tests, linters, type-checkers y profilers.

Si el `CLAUDE.md` o la configuración del proyecto dicen otra cosa, mandan ellos.

## Reglas

- **R-41** Al escribir tests unitarios o de integración (pytest ≥9): mantenlos herméticos (sin red real, reloj del sistema ni orden implícito). Usa fakes tipados que cumplan un `Protocol`, `tmp_path`, `monkeypatch` y el fixture nativo `subtests`. Motivo: `pytest-xdist` los ejecuta en paralelo de forma determinista y un refactor interno no los rompe.
  - Un fixture con `yield` ejecuta el teardown aunque el test falle.
  - `mock.patch("pkg.mod.Clase")` acopla el test a la ruta de import, y `MagicMock` acepta atributos inexistentes (un typo en el método pasa en verde). Prefiere un fake que `ty` pueda verificar.
- **R-42** Al probar parsers, serializadores, contratos complejos o código free-threaded: añade propiedades con Hypothesis (round-trip, idempotencia, oráculo, `RuleBasedStateMachine` para sistemas con estado), snapshots versionados (`syrupy` o `inline-snapshot`) para salidas estructuradas y pruebas de contención con `threading.Barrier` bajo `PYTHON_GIL=0` (build `3.14t`/`3.15t`). Motivo: los bugs viven en vacíos, Unicode, límites y carreras que un test de ejemplos no imagina.
- **R-43** En el bucle de desarrollo con humanos o agentes (EDD): convierte cada criterio en `GIVEN … WHEN … THEN …`, escribe el test, comprueba que falla por la lógica ausente (no por `ImportError` o error de sintaxis) y recién entonces implementa. Termina con la escalera barato → caro: `ruff check` → `ruff format --check` → `ty check` → `pytest` → seguridad e higiene. Informa comandos y salidas reales. Está prohibido borrar tests, debilitar aserciones o añadir `# noqa`, `# ty: ignore`, `skip` o `pragma: no cover` para poner la escalera en verde; una supresión excepcional lleva código de regla y justificación.
- **R-44** Al configurar CI en GitHub Actions: `permissions: contents: read`, `concurrency` con `cancel-in-progress`, versiones actuales de `actions/checkout` y `astral-sh/setup-uv` (ver referencias), `uv sync --frozen --all-groups`, cobertura con `branch = true` y `core = "sysmon"` (coverage con soporte PEP 669, ≥3.14) y matriz `3.14`/`3.15` (añade `3.14t`/`3.15t` si el código afirma soporte free-threaded). Motivo: mínima superficie de ataque y cobertura de ramas casi sin sobrecarga.
- **R-45** Al investigar latencia, CPU, fugas o bloqueos: mide antes de optimizar. En ≥3.15, `python -m profiling.sampling` (Tachyon, PEP 799, muestreo con <1 % de sobrecarga) con frame pointers por defecto (PEP 831). Memoria: `tracemalloc` (solo Python) o `memray` (también nativa). Lag del event loop con un monitor de latido. Proceso colgado: `python -m pdb -p <PID>` (≥3.14, PEP 768).

## Decidir

| Situación | Usa | Motivo |
|---|---|---|
| Lógica de dominio con dependencias externas | pytest + fake en memoria que cumple un `Protocol` | Sin fragilidad ante refactors; `ty` lo verifica |
| Varios casos independientes en un bucle | fixture `subtests` (pytest ≥9) | Reporta todos los fallos del lote |
| Parser, serializador o invariante numérico | Hypothesis | Casos borde y contraejemplo mínimo |
| Salida JSON, AST o CLI grande | `syrupy` o `inline-snapshot` | La deriva sale como diff revisable |
| Aserciones débiles en código crítico | `mutmut` o `cosmic-ray`, periódico | La cobertura de líneas no prueba comportamiento |
| Carreras en `3.14t`/`3.15t` | Bucle con `threading.Barrier` y `PYTHON_GIL=0` | Fuerza contención real en milisegundos |
| Tests async sobre ASGI | `anyio` (`pytest.mark.anyio`) o `pytest-asyncio` en modo auto, con `httpx.ASGITransport` | Sin puertos TCP reales |
| CPU, E/S o async de un servicio vivo en ≥3.15 | `profiling.sampling attach <PID>` | Sin reinicio, flamegraph, `--async-aware` |
| Fuga de memoria con extensiones C o Rust | `memray` (Python puro: `tracemalloc`) | `tracemalloc` no ve el `malloc` nativo |
| Proceso colgado | `pdb -p <PID>` y `python -m asyncio pstree <PID>` | Adjunta sin el riesgo de `gdb` |

Escalera de verificación (R-43): para en el primer peldaño que falle.

| Peldaño | Comando | Garantiza |
|---|---|---|
| 1 | `uv run ruff check . && uv run ruff format --check .` | Reglas AST, imports, formato |
| 2 | `uv run ty check` | Contratos de tipos |
| 3 | `uv run pytest tests/unit/test_target.py -q` | Reglas del módulo tocado |
| 4 | `uv run coverage run -m pytest && uv run coverage report` | Sin regresiones; ramas con `fail_under` |
| 5 | `uv run bandit -c pyproject.toml -r src && uv run deptry . && uv run vulture && uv run pip-audit` | SAST, dependencias, código muerto, CVE |

Con un hook de agente: `PostToolUse` corre los peldaños 1-2 sobre el archivo editado; `Stop` corre `pytest` y bloquea el cierre si falla, salvo que el payload traiga `stop_hook_active` verdadero (si no, entra en bucle). `PostToolUse` no puede bloquear: con exit 2 solo muestra `stderr` al agente. Contrato de hooks: `python-cli`.

## Gotchas

- Configura pytest en `[tool.pytest]` (TOML nativo, ≥9), no en `[tool.pytest.ini_options]`. `strict = true` activa `strict_config`, `strict_markers`, `strict_parametrization_ids` y `strict_xfail`: un marcador con typo falla en la colección.
- Hypothesis: el parámetro vigente es `st.characters(exclude_categories=("Cs",))`. El alias `blacklist_categories` es antiguo; úsalo solo si lo ves en código heredado y migra.
- `isinstance(True, int)` es `True`: al validar JSON o contratos numéricos añade `not isinstance(x, bool)`.
- No uses `python -W error` global en CI: un aviso de una dependencia rompe la build sin culpa tuya. Usa `filterwarnings = ["error", "ignore::…:paquete"]` en `[tool.pytest]` con cada excepción documentada y fechada.
- Con `filterwarnings = ["error"]`, `starlette.testclient` emite `StarletteDeprecationWarning` si hay `httpx` y no `httpx2`, y rompe la colección (comprobado con starlette 1.10 y httpx 0.29). Salidas: instala `httpx2`, prueba con `httpx.ASGITransport` (no emite el aviso) o añade `"ignore::starlette.exceptions.StarletteDeprecationWarning"` con fecha de revisión.
- `ruff check` no verifica el formato: el job de CI lleva también `ruff format --check .`.
- `"scripts/**/*.py" = ["T201"]` sin `"T20"` en `select` no hace nada: la regla nunca corre en `src/`. `known-first-party` debe coincidir con el paquete real bajo `src/`.
- `exclude-newer` en `[tool.uv]` anterior al lanzamiento de una versión de tu matriz impide resolver sus wheels (`cp315`, `cp315t`).
- Un test que pasa en serie y falla con `-n auto` delata estado global, puertos fijos o rutas compartidas. Reintentar lo oculta; aísla con `tmp_path`, puerto efímero (`port=0`) y fixtures locales. `--dist loadscope` agrupa por módulo o clase.
- Un `# ty: ignore` o `# noqa` sin código oculta el error real (comprobado: `ty` deja de avisar de `object + 1`). Estrecha el tipo con `isinstance` o lanza `TypeError`.
- Tachyon: `--flamegraph` es booleano; el archivo va con `-o report.html`. `--async-aware` es incompatible con `--mode`. Existe desde 3.15; en 3.14 usa `py-spy` o `scalene`.
- `python -X importtime=2` (≥3.14) es la medición que justifica una excepción de import local o `lazy import`.
- En `ty`, un `# ty: ignore` sobrante se detecta con `unused-ignore-comment = "warn"`.

## Checklist

| ID | Nivel | Comando | Falla si |
|---|---|---|---|
| CR-TEST-01 | CRITICAL | `uv run pytest -n auto` y `grep -rn -e urlopen -e 'requests\.' -e 'httpx\.' -e 'datetime.now' -e 'time.time' tests/` | Falla en paralelo (estado global compartido, dependencia de orden), o el `grep` halla red real o reloj del sistema sin fake ni fixture; revisa cada coincidencia (R-41) |
| CR-TEST-02 | CRITICAL | `git diff -U0 main -- tests/` (revisión manual) | Hay líneas `-def test_` sin reemplazo, `+` con `mark.skip`, `mark.xfail` o `noqa` sin ticket, o aserciones más débiles (R-43) |
| CR-TEST-03 | WARNING | `grep -rL hypothesis tests/` y revisión manual de parsers y código `3.15t` | Un parser o serializador no tiene propiedades Hypothesis (`exclude_categories`), o el código free-threaded no tiene tests con `threading.Barrier` bajo `PYTHON_GIL=0` (R-42) |
| CR-TEST-04 | SUGGESTION | `grep -n -e 'branch = true' -e 'core = "sysmon"' pyproject.toml` | No salen las dos líneas (R-44) |
| CR-LINT-01 | CRITICAL | `uv run ruff check . && uv run ruff format --check . && uv run ruff check --select PGH004 .` | Hay violaciones, formato divergente o `# noqa` sin código de regla (PGH004) (R-43) |
| CR-LINT-02 | WARNING | `grep -L '^permissions:' .github/workflows/*.yml`, `grep -L '^concurrency:' .github/workflows/*.yml` y revisión manual | Un workflow no declara `permissions` mínimos o `concurrency`, usa acciones desfasadas (`checkout` o `setup-uv` por debajo de la versión actual) o falta la matriz `3.14`/`3.15` (R-44) |

## Referencias

- [references/pytest-hypothesis.md](references/pytest-hypothesis.md): fixtures, fakes, async, xdist, benchmarks, Hypothesis, snapshots, mutación y contención free-threaded. Ábrelo al escribir o diseñar tests.
- [references/edd-ci-calidad.md](references/edd-ci-calidad.md): ciclo EDD, escalera con latencias, hooks de agente, `pyproject.toml` canónico, workflow de CI y versiones verificadas. Ábrelo al montar el bucle, la calidad o el CI.
- [references/perfilado.md](references/perfilado.md): Tachyon, `cProfile`, `importtime`, memoria, lag del event loop y `pdb -p`. Ábrelo al medir rendimiento.
- [references/ejemplos.md](references/ejemplos.md): snippets verificados y contrastes ❌/✅.

## Skills hermanas

- `python-typing`: `Protocol`, narrowing y configuración de `ty`.
- `python-architecture`: layout, `pyproject.toml`, uv, grupos de dependencias y publicación.
- `python-errors-security`: excepciones, `bandit`, secretos y supply-chain.
- `python-concurrency`: asyncio, free-threading y su diseño (aquí solo cómo probarlos).
