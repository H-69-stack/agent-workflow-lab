"""Run every verification check in order and report a single verdict.

Each check is a separate process on purpose: ``check_import`` and ``check_negative`` chdir into
the main system and initialise its runtime, which must not leak into the others' module state.

Run from ``backend/``::

    python -m tests.run_all
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
CHECKS = ("check_ladder", "check_export", "check_import", "check_negative", "check_api")


def main() -> int:
    failed: list[str] = []
    for name in CHECKS:
        print(f"\n{'=' * 78}\n{name}\n{'=' * 78}", flush=True)
        result = subprocess.run(
            [sys.executable, "-m", f"tests.{name}"],
            cwd=str(BACKEND),
            env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"},
        )
        if result.returncode != 0:
            failed.append(name)
            print(f"--> {name} FAILED (exit {result.returncode})", flush=True)

    print("\n" + "=" * 78)
    if failed:
        print("FAILED:", ", ".join(failed))
        return 1
    print(f"all {len(CHECKS)} checks passed:", ", ".join(CHECKS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
