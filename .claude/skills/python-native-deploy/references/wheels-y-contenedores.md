# Wheels multiplataforma, publicación y contenedores de producción

Verificado en diciembre de 2026: maturin-action v1.51.0, actions/checkout v7.0.1, actions/upload-artifact v7.0.2, actions/download-artifact v8.0.2, astral-sh/setup-uv v10.4.2, uv 0.14.0, granian 2.8.10. Confirma las versiones actuales antes de fijarlas. La imagen `ghcr.io/astral-sh/uv:<versión>` no se pudo descargar aquí; una revisión construyó el Dockerfile cambiando solo la línea `COPY --from` de uv por `pip install uv==0.14.0`: arranca con `--read-only` y se apaga limpio. El workflow de CI solo se comprobó como YAML.

## Wheels

- Compila por matriz con `PyO3/maturin-action@v1` (proyectos Rust) o `cibuildwheel` (C/C++/Cython).
  - Linux x86_64 y aarch64 en contenedores `manylinux` (`manylinux: auto`); `musllinux` si despliegas en Alpine.
  - macOS arm64 (x86_64 solo si exiges soporte legado) y Windows x64.
  - Con `abi3` o `abi3t` basta un wheel por arquitectura y SO, no uno por versión menor.
- Construye siempre con `--locked`: `Cargo.lock` y `uv.lock` versionados.
- Prueba el wheel resultante en `python3.15t` con `PYTHON_GIL=0` y comprueba `sys._is_gil_enabled() is False` antes de publicar.
- Publica solo desde GitHub Actions con Trusted Publishing: `permissions: id-token: write` en un `environment: pypi` protegido con aprobación. Genera atestaciones PEP 740. Si el entorno es regulado, incrusta SBOM en `.dist-info/sboms/` (PEP 770). Nunca un token estático tipo `PYPI_API_TOKEN`.
- Workflow completo al final de este archivo. Corrección respecto a la guía de origen: `actions/download-artifact` va en `@v8`, no `@v7`.

## Contenedor de producción con uv

Multi-etapa, determinista, mínimo y sin `root`.

1. **`builder`.** (La capa de dependencias usa `--no-install-project`; `--compile-bytecode` puede ir como flag o como `UV_COMPILE_BYTECODE=1`, que cuentan igual para CR-DEP-01 y CR-DEP-02.) Instala uv fijado desde `ghcr.io/astral-sh/uv:<versión>`. Copia primero solo `pyproject.toml` y `uv.lock` (caché de capas) y corre `uv sync --frozen --no-install-project --no-dev --compile-bytecode`. Luego copia `src/` y `uv sync --frozen --no-dev --no-editable --compile-bytecode`: instala el paquete como wheel real con `.pyc` precompilados. `UV_COMPILE_BYTECODE=1` equivale al flag.
2. **`runtime`.** Parte de `python:3.14-slim` (o `3.15-slim`, o distroless) y copia solo `/app/.venv`: sin `gcc`/`rustc`, sin uv, sin cachés ni dependencias de desarrollo.
3. **Endurecimiento.**
   - `USER appuser` sin privilegios; que la app no escriba en el sistema de archivos, para soportar `docker run --read-only`.
   - `PYTHONFAULTHANDLER=1` (trazas ante segfault o `SIGABRT`), `PYTHONUNBUFFERED=1` (logs sin pérdida al morir el contenedor) y `PATH="/app/.venv/bin:$PATH"`.
   - `STOPSIGNAL SIGTERM` y `ENTRYPOINT` en exec form directo sobre el servidor (granian), nunca `sh -c`: `SIGTERM` llega al PID 1 y dispara el apagado ordenado (lifespan y drenado de peticiones).
   - Evita `PYTHONOPTIMIZE=1` salvo auditoría: las validaciones de dominio no deben depender de `assert`.
4. **Validación.** `docker run --rm --read-only --entrypoint id <imagen> -u` debe dar un número distinto de `0` (sin `--entrypoint`, `-u` llegaría a granian).

## Workflow de wheels, prueba en 3.15t y publicación

YAML comprobado, no ejecutado. Para la prueba en free-threading el wheel de Linux debe ser `abi3t` (`abi3t-py315`, `requires-python = ">=3.15"`) o `cp314t`/`cp315t`; un wheel `abi3` no se instala en builds free-threaded.

```yaml
name: Build and Publish Native Wheels

on:
  push:
    tags: ["v*"]

permissions:
  contents: read

concurrency:
  group: release-${{ github.ref }}
  cancel-in-progress: false   # nunca cancelar una publicación en curso

jobs:
  build-wheels:
    name: Wheel (${{ matrix.os }} / ${{ matrix.target }})
    runs-on: ${{ matrix.os }}
    strategy:
      fail-fast: false
      matrix:
        include:
          - { os: ubuntu-latest, target: x86_64, manylinux: auto }
          - { os: ubuntu-24.04-arm, target: aarch64, manylinux: auto }
          - { os: macos-latest, target: aarch64, manylinux: "" }
          - { os: windows-latest, target: x64, manylinux: "" }
    steps:
      - uses: actions/checkout@v7
      - uses: PyO3/maturin-action@v1
        with:
          command: build
          target: ${{ matrix.target }}
          manylinux: ${{ matrix.manylinux }}
          args: --release --locked --out dist
      - uses: actions/upload-artifact@v7
        with:
          name: wheels-${{ matrix.os }}-${{ matrix.target }}
          path: dist

  sdist:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
      - uses: PyO3/maturin-action@v1
        with:
          command: sdist
          args: --out dist
      - uses: actions/upload-artifact@v7
        with:
          name: sdist
          path: dist

  test-free-threaded:
    needs: build-wheels
    runs-on: ubuntu-latest
    steps:
      - uses: actions/download-artifact@v8
        with:
          name: wheels-ubuntu-latest-x86_64
          path: dist
      - uses: astral-sh/setup-uv@v10
        with:
          version: "0.14.0"
      - name: Import under 3.15t with the GIL disabled
        env:
          PYTHON_GIL: "0"
        run: |
          uv venv --python 3.15t
          uv pip install dist/*.whl
          uv run --no-project python -c "import fastcodec, sys; assert sys._is_gil_enabled() is False"

  publish:
    needs: [build-wheels, sdist, test-free-threaded]
    runs-on: ubuntu-latest
    environment: pypi
    permissions:
      id-token: write   # OIDC Trusted Publishing + atestaciones PEP 740
    steps:
      - uses: actions/download-artifact@v8
        with:
          path: dist
          merge-multiple: true
      - uses: astral-sh/setup-uv@v10
        with:
          version: "0.14.0"
      - name: Publish to PyPI via OIDC
        run: uv publish dist/*
```
