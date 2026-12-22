# Wheels multiplataforma, publicación y contenedores de producción

Verificado en diciembre de 2026: maturin-action v1.51.0, actions/checkout v7.0.1, actions/upload-artifact v7.0.2, actions/download-artifact v8.0.2, astral-sh/setup-uv v10.4.2, uv 0.14.0, granian 2.8.10. Confirma las versiones actuales antes de fijarlas. La imagen `ghcr.io/astral-sh/uv:<versión>` no se pudo descargar en este entorno: el Dockerfile no se construyó (sin verificar).

## Wheels

- Compila por matriz con `PyO3/maturin-action@v1` (proyectos Rust) o `cibuildwheel` (C/C++/Cython).
  - Linux x86_64 y aarch64 en contenedores `manylinux` (`manylinux: auto`); `musllinux` si despliegas en Alpine.
  - macOS arm64 (x86_64 solo si exiges soporte legado) y Windows x64.
  - Con `abi3` o `abi3t` basta un wheel por arquitectura y SO, no uno por versión menor.
- Construye siempre con `--locked`: `Cargo.lock` y `uv.lock` versionados.
- Prueba el wheel resultante en `python3.15t` con `PYTHON_GIL=0` y comprueba `sys._is_gil_enabled() is False` antes de publicar.
- Publica solo desde GitHub Actions con Trusted Publishing: `permissions: id-token: write` en un `environment: pypi` protegido con aprobación. Genera atestaciones PEP 740 (sustituyen a las firmas PGP retiradas por PEP 761). Si el entorno es regulado, incrusta SBOM en `.dist-info/sboms/` (PEP 770). Nunca un token estático tipo `PYPI_API_TOKEN`.
- Workflow completo en `ejemplos.md`. Corrección respecto a la guía de origen: `actions/download-artifact` va en `@v8`, no `@v7`.

## Contenedor de producción con uv

Multi-etapa, determinista, mínimo y sin `root`.

1. **`builder`.** Instala uv fijado desde `ghcr.io/astral-sh/uv:<versión>`. Copia primero solo `pyproject.toml` y `uv.lock` (caché de capas) y corre `uv sync --frozen --no-install-project --no-dev --compile-bytecode`. Luego copia `src/` y `uv sync --frozen --no-dev --no-editable --compile-bytecode`: instala el paquete como wheel real con `.pyc` precompilados. `UV_COMPILE_BYTECODE=1` equivale al flag.
2. **`runtime`.** Parte de `python:3.14-slim` (o `3.15-slim`, o distroless) y copia solo `/app/.venv`: sin `gcc`/`rustc`, sin uv, sin cachés ni dependencias de desarrollo.
3. **Endurecimiento.**
   - `USER appuser` sin privilegios; que la app no escriba en el sistema de archivos, para soportar `docker run --read-only`.
   - `PYTHONFAULTHANDLER=1` (trazas ante segfault o `SIGABRT`), `PYTHONUNBUFFERED=1` (logs sin pérdida al morir el contenedor) y `PATH="/app/.venv/bin:$PATH"`.
   - `STOPSIGNAL SIGTERM` y `ENTRYPOINT` en exec form directo sobre el servidor (granian), nunca `sh -c`: `SIGTERM` llega al PID 1 y dispara el apagado ordenado (lifespan y drenado de peticiones).
   - Evita `PYTHONOPTIMIZE=1` salvo auditoría: las validaciones de dominio no deben depender de `assert`.
4. **Validación.** `docker run --rm --read-only <imagen>` y `id -u` distinto de `0`.
