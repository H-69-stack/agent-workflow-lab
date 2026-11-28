"""Runtime configuration.

Every path that points outside this repository is *reference data*, read-only.  The lab
never imports the main system's modules: it reads its declarative registries (skill
schemas, workflow YAML) and its frozen task set.  That is the whole coupling surface,
which is what makes the two systems independently deployable.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

#: ``backend/lab/config.py`` -> parents[0]=lab, [1]=backend, [2]=workflow-research-lab
LAB_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = LAB_ROOT.parent


def _env_path(name: str, default: Path) -> Path:
    raw = os.environ.get(name)
    return Path(raw).expanduser().resolve() if raw else default


@dataclass(frozen=True)
class Settings:
    """Resolved settings.  Override any path with an environment variable."""

    lab_root: Path = LAB_ROOT
    workspace: Path = _env_path("WRL_WORKSPACE", LAB_ROOT / "workspace")

    #: Read-only view of the main system.  Nothing here is ever written.
    main_system: Path = _env_path("WRL_MAIN_SYSTEM", REPO_ROOT / "magent-main")
    taskset: Path = field(default_factory=lambda: Path(""))
    classifiers: Path = field(default_factory=lambda: Path(""))

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "taskset", _env_path("WRL_TASKSET", self.main_system / "research/exp/taskset_v1_prepared.json")
        )
        object.__setattr__(
            self,
            "classifiers",
            _env_path("WRL_CLASSIFIERS", self.main_system / "workspace/research/benchmark/eval_classifiers"),
        )

    # derived
    @property
    def db_path(self) -> Path:
        return self.workspace / "lab.db"

    @property
    def experiments_dir(self) -> Path:
        return self.workspace / "experiments"

    @property
    def exports_dir(self) -> Path:
        return self.workspace / "exports"

    @property
    def cache_dir(self) -> Path:
        return self.workspace / "cache"

    def ensure(self) -> None:
        for path in (self.workspace, self.experiments_dir, self.exports_dir, self.cache_dir):
            path.mkdir(parents=True, exist_ok=True)

    def status(self) -> dict:
        """What the UI needs to tell the user about data readiness."""
        return {
            "lab_root": str(self.lab_root),
            "workspace": str(self.workspace),
            "main_system": {
                "path": str(self.main_system),
                "exists": self.main_system.is_dir(),
                "skills": (self.main_system / "skills").is_dir(),
                "agents": (self.main_system / "agents").is_dir(),
                "workflows": (self.main_system / "config/workflows").is_dir(),
            },
            "taskset": {"path": str(self.taskset), "exists": self.taskset.is_file()},
            "classifiers": {
                "path": str(self.classifiers),
                "exists": (self.classifiers / "manifest.json").is_file(),
            },
        }


settings = Settings()
