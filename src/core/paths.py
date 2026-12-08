"""Portable path resolution for source checkouts and packaged macOS .app bundles."""

import os
from pathlib import Path


APP_SUPPORT_NAME = "EVO AI"


def get_project_root() -> Path:
    """Return the root containing `src/` (repo root or `.app/Contents/Resources`)."""
    env_root = os.environ.get("EVO_ROOT_DIR")
    if env_root:
        return Path(env_root).expanduser().resolve()
    return Path(__file__).resolve().parents[2]


def is_packaged_app() -> bool:
    """Return True when running from inside a macOS .app bundle."""
    resolved = str(Path(__file__).resolve())
    return ".app/Contents/" in resolved or os.environ.get("EVO_PACKAGED") == "1"


def get_data_dir() -> Path:
    """Return writable data directory (`repo/data` in dev, `~/Library/Application Support/EVO AI/data` in .app)."""
    env_data = os.environ.get("EVO_DATA_DIR")
    if env_data:
        path = Path(env_data).expanduser().resolve()
    elif is_packaged_app():
        path = Path.home() / "Library" / "Application Support" / APP_SUPPORT_NAME / "data"
    else:
        path = get_project_root() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def resolve_model_file(relative_path: str | Path) -> Path:
    """Find a model file in writable user data dir first, then bundled Resources/data/models."""
    rel = Path(relative_path)
    user_candidate = get_data_dir() / "models" / rel
    if user_candidate.is_file():
        return user_candidate

    bundled_candidate = get_project_root() / "data" / "models" / rel
    if bundled_candidate.is_file():
        return bundled_candidate

    return user_candidate


def resolve_model_dir(relative_path: str | Path) -> Path:
    """Find a model directory in writable user data dir first, then bundled Resources/data/models."""
    rel = Path(relative_path)
    user_candidate = get_data_dir() / "models" / rel
    if user_candidate.is_dir():
        return user_candidate

    bundled_candidate = get_project_root() / "data" / "models" / rel
    if bundled_candidate.is_dir():
        return bundled_candidate

    return user_candidate
