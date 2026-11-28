"""Run every verification check in order and report a single verdict.

Each check is a separate process on purpose: ``check_import`` and ``check_negative`` chdir into
the main system and initialise its runtime, which must not leak into the others' module state.
``check_llm`` skips its live section when no API key is configured, so the suite stays runnable
offline.  ``check_search`` is likewise small (two tasks, four arms) on purpose: it verifies that
the S/A channel is wired and that its search space is not degenerate.  The publishable
four-arm table over the 17 non-flat solvable tasks is a separate, much longer run whose numbers
are recorded in ``docs/sa-results.md``.

Run from ``backend/``::

    python -m tests.run_all

Add ``--no-llm`` to skip the one check that spends real tokens.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
CHECKS = (
    "check_ladder",
    "check_search",
    "check_export",
    "check_import",
    "check_negative",
    "check_api",
    "check_llm",
)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    names = [name for name in CHECKS if not (name == "check_llm" and "--no-llm" in argv)]
    if "check_llm" not in names:
        print("skipping check_llm (--no-llm): the live model path was not exercised.", flush=True)

    failed: list[str] = []
    for name in names:
        print(f"\n{'=' * 78}\n{name}\n{'=' * 78}", flush=True)
        result = subprocess.run(
            [sys.executable, "-m", f"tests.{name}"],
            cwd=str(BACKEND),
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        if result.returncode != 0:
            failed.append(name)
            print(f"--> {name} FAILED (exit {result.returncode})", flush=True)

    print("\n" + "=" * 78)
    if failed:
        print("FAILED:", ", ".join(failed))
        return 1
    print(f"all {len(names)} checks passed:", ", ".join(names))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
