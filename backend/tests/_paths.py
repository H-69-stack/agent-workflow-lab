"""Resolve the three roots the verification scripts need, from this file's location.

Hard-coding ``D:\\...`` here would make the checks machine-specific, and the workspace path
contains non-ASCII segments that have already produced mojibake once when a UTF-8 literal
went through a GBK console.  ``__file__`` has none of those problems.
"""

from __future__ import annotations

import sys
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
BACKEND = TESTS_DIR.parent                  # workflow-research-lab/backend
LAB_ROOT = BACKEND.parent                   # workflow-research-lab
REPO_ROOT = LAB_ROOT.parent                 # the directory holding both systems
MAIN_SYSTEM = REPO_ROOT / "magent-main"


def add_to_path(*paths: Path) -> None:
    for path in reversed(paths):
        text = str(path)
        if text not in sys.path:
            sys.path.insert(0, text)
