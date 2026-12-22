# Ejemplos verificados

Verificados en diciembre de 2026 con `uv run --script` (CPython 3.15.0, pydantic 2.14.4) y `ty` 1.5.0. Confirma las versiones actuales antes de fijarlas.

## Hook fail-closed con PEP 723

Contrato: JSON de entrada tolerante, solo JSON en `stdout`, diagnósticos en `stderr`, `0` allow y `2` block. Entrada inválida, vacía, timeout y excepción interna dan `2`.

```python
# /// script
# requires-python = ">=3.14"
# dependencies = ["pydantic>=2.12"]
# [tool.uv]
# exclude-newer = "2026-12-01T00:00:00Z"
# ///
import argparse
import json
import queue
import sys
import threading
from typing import Final, Literal, NoReturn

from pydantic import BaseModel, ConfigDict, Field, ValidationError

EXIT_ALLOW: Final = 0
EXIT_ERROR: Final = 1  # input/usage error that is NOT a security verdict
EXIT_BLOCK: Final = 2
FORBIDDEN: Final = ("API_KEY", "SECRET_TOKEN", "PRIVATE_KEY")


class HookInput(BaseModel):
    model_config = ConfigDict(extra="ignore")  # tolerant input

    target_file: str
    patterns: list[str] = Field(default_factory=list)


class Verdict(BaseModel):
    decision: Literal["ALLOW", "BLOCK"]
    message: str


def log(message: str) -> None:
    sys.stderr.write(f"[policy_guard] {message}\n")


def finish(verdict: Verdict) -> NoReturn:
    sys.stdout.write(verdict.model_dump_json() + "\n")  # only JSON on stdout
    sys.stdout.flush()
    sys.exit(EXIT_ALLOW if verdict.decision == "ALLOW" else EXIT_BLOCK)


def read_stdin(timeout: float) -> str | None:
    if sys.stdin is None or sys.stdin.isatty():
        return None
    inbox: queue.Queue[str] = queue.Queue(maxsize=1)
    threading.Thread(target=lambda: inbox.put(sys.stdin.read()), daemon=True).start()
    try:
        return inbox.get(timeout=timeout)
    except queue.Empty:
        return None


def check(args: argparse.Namespace) -> None:
    raw = read_stdin(args.timeout)
    if not raw:  # timeout or empty stdin: a security hook cannot assume "nothing to check"
        finish(Verdict(decision="BLOCK", message="no input received"))
    try:
        payload = HookInput.model_validate_json(raw)
    except ValidationError as err:
        log(str(err))
        finish(Verdict(decision="BLOCK", message="invalid input"))
    if any(t in p for p in payload.patterns for t in FORBIDDEN):
        finish(Verdict(decision="BLOCK", message="secret pattern detected"))
    finish(Verdict(decision="ALLOW", message=f"{payload.target_file} ok"))


def build_parser() -> argparse.ArgumentParser:
    # 3.15: suggest_on_error and color already default to True; color honours NO_COLOR and isatty
    parser = argparse.ArgumentParser(prog="policy_guard", suggest_on_error=True)
    parser.add_argument("--timeout", type=float, default=1.0)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check").set_defaults(handler=check)
    return parser


def main() -> None:
    args = build_parser().parse_args()  # usage errors: argparse exits with 2 (see gotchas)
    try:
        args.handler(args)
    except SystemExit:
        raise
    except Exception as err:  # uncaught would exit 1 = fail-open in most hosts
        log(f"internal error: {err!r}")
        finish(Verdict(decision="BLOCK", message="internal error"))


if __name__ == "__main__":
    main()
```

Uso: `echo '{"target_file":"a.py","patterns":["MY_API_KEY"]}' | uv run --script policy_guard.py check` imprime el veredicto BLOCK y sale con `2`. El campo extra `"new": 1` en la entrada se ignora y el resultado es ALLOW.

## ❌ stdout contaminado y salida 0 tras un rechazo

```python
import json
import sys


def bad_hook(file_path: str) -> None:
    print("Starting policy audit...")
    print("\033[91mPolicy violation detected\033[0m")
    print(json.dumps({"status": "REJECTED", "file": file_path}))
    sys.exit(0)


bad_hook("a.py")
```

Falla: `json.load` sobre su `stdout` da `JSONDecodeError` por el banner y el ANSI, y el código `0` dice «éxito» tras un rechazo.

## ✅ stdout solo JSON, diagnóstico en stderr, 2 para bloquear

```python
import json
import sys
from typing import NoReturn


def good_hook(file_path: str, compliant: bool) -> NoReturn:
    sys.stderr.write("policy evaluation done\n")
    sys.stdout.write(json.dumps({"compliant": compliant, "file": file_path}) + "\n")
    sys.exit(0 if compliant else 2)


good_hook("a.py", False)
```

## ❌ Fallo abierto por excepción no controlada

```python
import sys


def main() -> None:
    raise RuntimeError("bug")


main()
```

Falla: sale con `1`, que muchos hosts tratan como error no bloqueante: la acción continúa.

## ✅ Fallo cerrado en el punto de entrada

```python
import sys


def main() -> None:
    raise RuntimeError("bug")


if __name__ == "__main__":
    try:
        main()
    except Exception as err:
        sys.stderr.write(f"internal error: {err!r}\n")
        sys.exit(2)
```

Sale con `2`.
