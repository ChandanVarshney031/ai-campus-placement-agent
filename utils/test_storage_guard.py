"""
Test Storage Path Isolation & Project Data Folder Guard (#2940)
=================================================================
Ensures automated tests redirect all configurable writable storage paths
(`STORAGE_DIR`, `UPLOAD_FOLDER`, `REPORT_FOLDER`, `BACKUP_DIR`,
`DATABASE_PATH`, `DEV_DATABASE_PATH`, `Config.*`, `app.config[...]`, and
environment overrides) into a temporary directory and fails the test session if
any new or modified files appear in the repository's data folders (`data/`,
`uploads/`, `reports/`, `backups/`).
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
import os
from pathlib import Path
import sys
from typing import Any, Iterator, Mapping, MutableMapping, Optional, Sequence

GUARDED_FOLDERS: tuple[str, ...] = ("data", "uploads", "reports", "backups")

ENV_PATH_KEYS: tuple[str, ...] = (
    "STORAGE_DIR",
    "UPLOAD_FOLDER",
    "REPORT_FOLDER",
    "BACKUP_DIR",
    "BACKUP_FOLDER",
    "DATABASE_PATH",
    "DEV_DATABASE_PATH",
    "ASYNC_TASK_DB_PATH",
)

_UNSET = object()


class ProjectStorageLeakError(AssertionError):
    """Raised when a test creates or modifies files in project data folders."""


@dataclass(frozen=True)
class IsolatedStoragePaths:
    """Temporary directory layout assigned to a test run or test case."""

    root: Path
    storage_dir: Path
    upload_dir: Path
    report_dir: Path
    backup_dir: Path
    data_dir: Path
    db_path: Path
    dev_db_path: Path
    async_task_db_path: Path

    def as_dict(self) -> dict[str, str]:
        """Return a serializable dictionary of configured string paths."""
        return {
            "root": str(self.root),
            "storage_dir": str(self.storage_dir),
            "upload_dir": str(self.upload_dir),
            "report_dir": str(self.report_dir),
            "backup_dir": str(self.backup_dir),
            "data_dir": str(self.data_dir),
            "db_path": str(self.db_path),
            "dev_db_path": str(self.dev_db_path),
            "async_task_db_path": str(self.async_task_db_path),
        }


def build_isolated_paths(
    temp_root: Path | str,
    *,
    create_dirs: bool = True,
) -> IsolatedStoragePaths:
    """Construct temporary storage paths beneath ``temp_root``."""
    root = Path(temp_root)
    storage_dir = root / "storage"
    upload_dir = root / "uploads"
    report_dir = root / "reports"
    backup_dir = root / "backups"
    data_dir = root / "data"
    db_path = root / "test_placement_agent.db"
    dev_db_path = root / "test_placement_agent_dev.db"
    async_task_db_path = root / "test_async_tasks.db"

    if create_dirs:
        for directory in (root, storage_dir, upload_dir, report_dir, backup_dir, data_dir):
            directory.mkdir(parents=True, exist_ok=True)

    return IsolatedStoragePaths(
        root=root,
        storage_dir=storage_dir,
        upload_dir=upload_dir,
        report_dir=report_dir,
        backup_dir=backup_dir,
        data_dir=data_dir,
        db_path=db_path,
        dev_db_path=dev_db_path,
        async_task_db_path=async_task_db_path,
    )


def seed_session_temp_env(
    temp_root: Path | str,
    environ: Optional[MutableMapping[str, str]] = None,
) -> IsolatedStoragePaths:
    """Populate unset storage environment variables before importing app/config.

    Uses ``setdefault`` so explicit CI or caller overrides remain intact while
    preventing import-time directory creation inside the project tree.
    """
    env = os.environ if environ is None else environ
    paths = build_isolated_paths(temp_root, create_dirs=True)
    defaults = {
        "STORAGE_DIR": str(paths.storage_dir),
        "UPLOAD_FOLDER": str(paths.upload_dir),
        "REPORT_FOLDER": str(paths.report_dir),
        "BACKUP_DIR": str(paths.backup_dir),
        "BACKUP_FOLDER": str(paths.backup_dir),
        "DATABASE_PATH": str(paths.db_path),
        "DEV_DATABASE_PATH": str(paths.dev_db_path),
        "ASYNC_TASK_DB_PATH": str(paths.async_task_db_path),
    }
    for key, value in defaults.items():
        if not (env.get(key) or "").strip():
            env[key] = value
    return paths


def _record_path_metadata(file_path: Path) -> Optional[tuple[int, int]]:
    try:
        stat = file_path.lstat()
    except OSError:
        return None
    return (int(stat.st_size), int(getattr(stat, "st_mtime_ns", int(stat.st_mtime * 1e9))))


def capture_directory_snapshot(
    root_dir: Path | str,
    folders: Sequence[str] = GUARDED_FOLDERS,
) -> dict[str, tuple[int, int]]:
    """Snapshot file sizes and nanosecond mtimes in guarded project folders."""
    root = Path(root_dir)
    snapshot: dict[str, tuple[int, int]] = {}
    for folder in folders:
        folder_path = root / folder
        if not folder_path.exists():
            continue
        for dirpath, _dirnames, filenames in os.walk(folder_path):
            base = Path(dirpath)
            for name in filenames:
                file_path = base / name
                try:
                    rel = file_path.relative_to(root).as_posix()
                except ValueError:
                    rel = str(file_path)
                meta = _record_path_metadata(file_path)
                if meta is not None:
                    snapshot[rel] = meta
    return snapshot


def find_directory_mutations(
    root_dir: Path | str,
    before_snapshot: Mapping[str, tuple[int, int]],
    folders: Sequence[str] = GUARDED_FOLDERS,
) -> dict[str, list[str]]:
    """Return lists of ``added`` and ``modified`` files since ``before_snapshot``."""
    after_snapshot = capture_directory_snapshot(root_dir, folders=folders)
    added = sorted(path for path in after_snapshot if path not in before_snapshot)
    modified = sorted(
        path
        for path, meta in after_snapshot.items()
        if path in before_snapshot and before_snapshot[path] != meta
    )
    return {"added": added, "modified": modified}


def format_mutation_failure(mutations: Mapping[str, Sequence[str]]) -> str:
    """Format a clear diagnostic message listing leaked project folder writes."""
    added = list(mutations.get("added") or [])
    modified = list(mutations.get("modified") or [])
    lines = [
        "Tests wrote to guarded project data folders instead of a temporary directory:",
    ]
    if added:
        lines.append("  Added files:")
        lines.extend(f"    - {path}" for path in added)
    if modified:
        lines.append("  Modified files:")
        lines.extend(f"    - {path}" for path in modified)
    lines.append(
        "Use the `isolated_storage_paths` (or `tmp_path`) fixture and avoid writing "
        "to real `data/`, `uploads/`, `reports/`, or `backups/` paths."
    )
    return "\n".join(lines)


def assert_no_directory_mutations(
    root_dir: Path | str,
    before_snapshot: Mapping[str, tuple[int, int]],
    folders: Sequence[str] = GUARDED_FOLDERS,
) -> None:
    """Raise ``ProjectStorageLeakError`` if any guarded folder has new or edited files."""
    mutations = find_directory_mutations(root_dir, before_snapshot, folders=folders)
    if mutations["added"] or mutations["modified"]:
        raise ProjectStorageLeakError(format_mutation_failure(mutations))


@contextmanager
def apply_temp_storage_paths(
    temp_root: Path | str,
    *,
    config_module: Any = None,
    app: Any = None,
    environ: Optional[MutableMapping[str, str]] = None,
    create_dirs: bool = True,
) -> Iterator[IsolatedStoragePaths]:
    """Point all configurable storage paths to ``temp_root`` and restore on exit."""
    paths = build_isolated_paths(temp_root, create_dirs=create_dirs)
    env = os.environ if environ is None else environ

    env_updates = {
        "STORAGE_DIR": str(paths.storage_dir),
        "UPLOAD_FOLDER": str(paths.upload_dir),
        "REPORT_FOLDER": str(paths.report_dir),
        "BACKUP_DIR": str(paths.backup_dir),
        "BACKUP_FOLDER": str(paths.backup_dir),
        "DATABASE_PATH": str(paths.db_path),
        "DEV_DATABASE_PATH": str(paths.dev_db_path),
        "ASYNC_TASK_DB_PATH": str(paths.async_task_db_path),
    }
    prev_env: dict[str, Any] = {key: env.get(key, _UNSET) for key in env_updates}
    for key, value in env_updates.items():
        env[key] = value

    prev_cfg_attrs: dict[str, Any] = {}
    prev_cfg_cls_attrs: dict[str, Any] = {}
    cfg_cls = getattr(config_module, "Config", None) if config_module is not None else None

    if config_module is not None:
        module_updates = {
            "STORAGE_DIR": paths.storage_dir,
            "UPLOAD_FOLDER": paths.upload_dir,
            "REPORT_FOLDER": paths.report_dir,
            "BACKUP_DIR": paths.backup_dir,
            "BACKUP_FOLDER": str(paths.backup_dir),
            "DATABASE_PATH": str(paths.db_path),
            "DEV_DATABASE_PATH": str(paths.dev_db_path),
        }
        for attr, value in module_updates.items():
            prev_cfg_attrs[attr] = getattr(config_module, attr, _UNSET)
            setattr(config_module, attr, value)

    if cfg_cls is not None:
        cls_updates = {
            "STORAGE_DIR": str(paths.storage_dir),
            "UPLOAD_FOLDER": str(paths.upload_dir),
            "REPORT_FOLDER": str(paths.report_dir),
            "BACKUP_DIR": str(paths.backup_dir),
            "BACKUP_FOLDER": str(paths.backup_dir),
            "DATABASE_PATH": str(paths.db_path),
            "DEV_DATABASE_PATH": str(paths.dev_db_path),
        }
        for attr, value in cls_updates.items():
            prev_cfg_cls_attrs[attr] = getattr(cfg_cls, attr, _UNSET)
            setattr(cfg_cls, attr, value)

    prev_app_cfg: dict[str, Any] = {}
    if app is not None and hasattr(app, "config") and isinstance(app.config, MutableMapping):
        app_updates = {
            "STORAGE_DIR": str(paths.storage_dir),
            "UPLOAD_FOLDER": str(paths.upload_dir),
            "REPORT_FOLDER": str(paths.report_dir),
            "BACKUP_DIR": str(paths.backup_dir),
            "BACKUP_FOLDER": str(paths.backup_dir),
            "DATABASE_PATH": str(paths.db_path),
            "DEV_DATABASE_PATH": str(paths.dev_db_path),
        }
        for key, value in app_updates.items():
            prev_app_cfg[key] = app.config.get(key, _UNSET)
            app.config[key] = value

    # Redirect loaded service module path defaults that point to repo data/ folders
    prev_counters_path = _UNSET
    counters_mod = sys.modules.get("utils.anonymous_usage_counters")
    if counters_mod is not None and hasattr(counters_mod, "DEFAULT_COUNTERS_PATH"):
        prev_counters_path = getattr(counters_mod, "DEFAULT_COUNTERS_PATH")
        setattr(counters_mod, "DEFAULT_COUNTERS_PATH", paths.data_dir / "usage_counters.json")

    try:
        yield paths
    finally:
        if counters_mod is not None and prev_counters_path is not _UNSET:
            setattr(counters_mod, "DEFAULT_COUNTERS_PATH", prev_counters_path)

        if app is not None and prev_app_cfg:
            for key, old in prev_app_cfg.items():
                if old is _UNSET:
                    app.config.pop(key, None)
                else:
                    app.config[key] = old

        if cfg_cls is not None:
            for attr, old in prev_cfg_cls_attrs.items():
                if old is _UNSET:
                    try:
                        delattr(cfg_cls, attr)
                    except AttributeError:
                        pass
                else:
                    setattr(cfg_cls, attr, old)

        if config_module is not None:
            for attr, old in prev_cfg_attrs.items():
                if old is _UNSET:
                    try:
                        delattr(config_module, attr)
                    except AttributeError:
                        pass
                else:
                    setattr(config_module, attr, old)

        for key, old in prev_env.items():
            if old is _UNSET:
                env.pop(key, None)
            else:
                env[key] = old
